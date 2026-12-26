package org.moonpool.android.loader

import android.os.Handler
import android.os.Looper
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.portal.MiniAppIdentity
import org.moonpool.android.portal.PackageLoader
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.ProfileDirectory
import org.moonpool.android.portal.RegistrationStore
import org.moonpool.android.portal.StoreStage
import org.moonpool.android.portal.StoredBinding

/**
 * L04, L12, L26: the registry against records and Profiles in memory. A case is
 * a list of steps over several processes, and its report is what happened, in
 * order: every record written, Profile made and store emptied, and every answer.
 * Here a process can end at any point, a write can fail and WebView can stay
 * silent, which the device does not do on demand.
 */
internal class RegistryModel(private val harness: Harness) {
    private val identity = MiniAppIdentity.of("com.example.loader.model")

    fun execute(): JSONObject = JSONObject()
        .put("unsupported", case { process(supported = false).open().prepare() })
        .put("first", case { process().open().prepare().open().prepare() })
        .put(
            "found",
            case {
                process().prepare().written()
                process().open().open()
                profiles.clear()
                process().open().prepare()
            },
        )
        .put(
            "lost",
            case {
                process().prepare()
                process().open().prepare()
                process().prepare().written()
                process().prepare()
            },
        )
        .put(
            "interrupted",
            case {
                process(silent = true).begin().written()
                process().open().prepare().open()
            },
        )
        .put(
            "interruptedAndLost",
            case {
                process(silent = true).begin()
                process().open().prepare()
            },
        )
        .put("notRecorded", case { process(failing = StoreStage.NEW).prepare().open().prepare() })
        .put("notFinished", case { process(failing = StoreStage.UNCONFIRMED).prepare().open().prepare() })
        .put(
            "notConfirmed",
            case {
                process().prepare().written()
                process(failing = StoreStage.CONFIRMED).open().open()
            },
        )
        .put("together", case { process(silent = true).apply { begin(); begin(); answer(); awaitAll() } })
        .put("silent", case { process(silent = true).prepare(SHORT_MS).prepare(SHORT_MS).open().answer().open() })
        .put("currentRule", case { stored(StoreStage.CONFIRMED); process().open().prepare() })
        .put("otherRule", case { stored(StoreStage.CONFIRMED, rule = OLD_RULE); process().open().prepare() })
        .put("otherRuleUnconfirmed", case { stored(StoreStage.UNCONFIRMED, rule = OLD_RULE); process().open().prepare() })
        .put(
            "otherRuleLost",
            case { stored(StoreStage.UNCONFIRMED, rule = OLD_RULE); profiles.clear(); process().open().prepare() },
        )
        .put("otherRuleNew", case { stored(StoreStage.NEW, rule = OLD_RULE); process().open().prepare() })
        .put("orphan", case { profiles += identity.profileName; process().open().prepare() })
        .put("claimed", case { owners[identity.profileName] = OTHER; process().open().prepare() })
        .put(
            "conflicts",
            JSONObject().apply {
                for (stage in StoreStage.entries) {
                    for (kept in listOf(true, false)) {
                        for ((what, plant) in CONFLICTS) {
                            put(
                                "$what ${stage.name} ${if (kept) "kept" else "lost"}",
                                case {
                                    stored(stage)
                                    plant(this)
                                    if (!kept) profiles.clear()
                                    process().open().prepare()
                                },
                            )
                        }
                    }
                }
            },
        )

    private fun case(steps: Disk.() -> Unit): JSONObject {
        val disk = Disk()
        disk.steps()
        val binding = disk.bindings[identity.id]
        return JSONObject().put("log", JSONArray(disk.log))
            .put("record", binding?.let { "${it.stage.name} ${it.eligibility}" } ?: JSONObject.NULL)
            .put("profile", identity.profileName in disk.profiles)
    }

    /** What outlives a process: the records, and the Profiles that WebView has written down. */
    private inner class Disk {
        val bindings = HashMap<String, StoredBinding>()
        val owners = HashMap<String, String>()
        val profiles = HashSet<String>()
        val log = ArrayList<String>()

        fun process(supported: Boolean = true, silent: Boolean = false, failing: StoreStage? = null): Process {
            log += "process"
            return Process(this, supported, silent, failing)
        }

        /** A registration of an earlier process, with its Profile. */
        fun stored(stage: StoreStage, rule: String = PackageLoader.STORE_RULE) {
            bindings[identity.id] = StoredBinding(identity.id, identity.origin, identity.profileName, rule, stage)
            owners[identity.profileName] = identity.id
            profiles += identity.profileName
        }
    }

    /**
     * One process of the host app. A [silent] WebView says that a store is empty
     * only when told to [answer]. The first record of the stage [failing] fails.
     */
    private inner class Process(
        private val disk: Disk,
        private val supported: Boolean,
        private val silent: Boolean,
        private var failing: StoreStage?,
    ) : ProfileDirectory(), RegistrationStore {
        private val profiles = HashSet(disk.profiles)
        private val emptied = ArrayList<() -> Unit>()
        private val pending = ArrayList<CompletableFuture<PortalRegistry.Outcome>>()

        fun open(): Process = apply {
            disk.log += "open: " + describe(harness.onUi { PortalRegistry(this, this).bind(identity) })
        }

        /** Every call uses a registry of its own: what they share belongs to the process. */
        fun prepare(limitMs: Long = LONG_MS): Process = apply {
            begin(limitMs)
            awaitAll()
        }

        fun begin(limitMs: Long = LONG_MS): Process = apply {
            val answer = CompletableFuture<PortalRegistry.Outcome>()
            pending += answer
            harness.onUi {
                var returned = false
                PortalRegistry(this, this, limitMs).prepare(identity) {
                    if (!returned) disk.log += "answered too early"
                    if (!answer.complete(it)) disk.log += "answered twice"
                }
                returned = true
            }
        }

        fun awaitAll(): Process = apply {
            pending.forEach { disk.log += "prepare: " + describe(it.get(LONG_MS, TimeUnit.MILLISECONDS)) }
            pending.clear()
        }

        fun answer(): Process = apply {
            harness.onUi(::release)
        }

        private fun release() = emptied.toList().also { emptied.clear() }.forEach { it() }

        /** WebView writes down its Profiles, which the next process then finds. */
        fun written() {
            disk.profiles += profiles
        }

        override fun bindingFor(id: String) = disk.bindings[id]

        override fun ownerOf(profileName: String) = disk.owners[profileName]

        override fun record(binding: StoredBinding): Boolean {
            if (binding.stage == failing) {
                failing = null
                disk.log += "record ${binding.stage.name}: failed"
                return false
            }
            disk.log += "record ${binding.stage.name}"
            disk.bindings[binding.id] = binding
            disk.owners[binding.profileName] = binding.id
            return true
        }

        override fun supported() = supported

        override fun exists(name: String) = name in profiles

        override fun create(name: String) {
            disk.log += "create"
            profiles += name
        }

        override fun empty(name: String, done: () -> Unit) {
            disk.log += "empty"
            emptied += done
            if (!silent) Handler(Looper.getMainLooper()).post(::release)
        }
    }

    private companion object {
        const val OLD_RULE = "worker-src-none/0"
        const val OTHER = "com.example.loader.other"
        const val LONG_MS = 20_000L
        const val SHORT_MS = 200L

        val CONFLICTS: Map<String, Disk.() -> Unit> = mapOf(
            "origin" to { change { it.copy(origin = "https://mp-other.invalid") } },
            "Profile" to { change { it.copy(profileName = "moonpool-v1-other") } },
            "owner" to { owners.keys.toList().forEach { owners[it] = OTHER } },
        )

        fun Disk.change(edit: (StoredBinding) -> StoredBinding) = bindings.replaceAll { _, binding -> edit(binding) }

        fun describe(outcome: PortalRegistry.Outcome) = when (outcome) {
            is PortalRegistry.Outcome.Bound -> if (outcome.created) "CREATED" else "VERIFIED"
            is PortalRegistry.Outcome.Refused -> outcome.refusal.name
        }
    }
}
