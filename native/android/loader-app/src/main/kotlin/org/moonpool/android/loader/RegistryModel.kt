package org.moonpool.android.loader

import android.os.Handler
import android.os.Looper
import java.io.File
import java.lang.ref.WeakReference
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.http.NativeSessions
import org.moonpool.android.portal.Erasing
import org.moonpool.android.portal.HostAccount
import org.moonpool.android.portal.MiniAppIdentity
import org.moonpool.android.portal.PackageLoader
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.ProfileDirectory
import org.moonpool.android.portal.Refusal
import org.moonpool.android.portal.RegistrationStore
import org.moonpool.android.portal.StoreStage
import org.moonpool.android.portal.StoredBinding

/**
 * L04, L12, L26: the registry against records and Profiles in memory. A case is
 * a list of steps over several processes, and its report is what happened, in
 * order: every record written, Profile made and store emptied, and every answer.
 * Here a process can end at any point, a write can fail and WebView can stay
 * silent or throw, which the device does not do on demand.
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
        // The second caller comes after the first has given up, and hears of the end of the same emptying.
        .put("joinedLate", case { process(silent = true).prepare(SHORT_MS).begin().answer().awaitAll() })
        .put("notMade", case { process(throwing = "create").prepare().open().prepare() })
        .put(
            "notEmptied",
            case { process(silent = true, throwing = "empty").prepare().answer().open().begin().answer().awaitAll() },
        )
        // A caller keeps a whole screen alive as long as something here holds its callback.
        .put("forgotten", case { process().forgets(LONG_MS) })
        .put("forgottenLate", case { process(silent = true).forgets(SHORT_MS).answer().open() })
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

        fun process(
            supported: Boolean = true,
            silent: Boolean = false,
            failing: StoreStage? = null,
            throwing: String? = null,
        ): Process {
            log += "process"
            return Process(this, supported, silent, failing, throwing)
        }

        /** A registration of an earlier process, with its Profile. */
        fun stored(stage: StoreStage, rule: String = PackageLoader.STORE_RULE) {
            bindings[identity.id] = StoredBinding(identity.id, identity.origin, identity.profileName, rule, stage, HostAccount.NONE.key)
            owners[identity.profileName] = identity.id
            profiles += identity.profileName
        }
    }

    /**
     * One process of the host app. A [silent] WebView says that a store is empty
     * only when told to [answer]. The first record of the stage [failing] fails.
     * The first call of the method [throwing] throws once it has done its work,
     * which leaves the most behind.
     */
    private inner class Process(
        private val disk: Disk,
        private val supported: Boolean,
        private val silent: Boolean,
        private var failing: StoreStage?,
        private var throwing: String?,
    ) : ProfileDirectory(), RegistrationStore {
        private val profiles = HashSet(disk.profiles)
        private val emptied = ArrayList<() -> Unit>()
        private val pending = ArrayList<CompletableFuture<PortalRegistry.Outcome>>()
        private val sessions = NativeSessions(lazy { error("no request here") }, File(harness.context.cacheDir, "registry-model"))

        fun open(): Process = apply {
            disk.log += "open: " + describe(harness.onUi { registry().bind(identity, HostAccount.NONE) })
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
                try {
                    registry(limitMs).prepare(identity, HostAccount.NONE) {
                        if (!returned) disk.log += "answered too early"
                        if (!answer.complete(it)) disk.log += "answered twice"
                    }
                } catch (_: IllegalStateException) {
                    // A host app that is not in a call of its own would end here.
                    disk.log += "threw"
                    pending -= answer
                }
                returned = true
            }
            // The native session comes first, so the Profile's turn is a little later.
            val deadline = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(LONG_MS)
            while (!answer.isDone && harness.onUi { emptied.isEmpty() } && System.nanoTime() < deadline) Thread.sleep(5)
        }

        fun awaitAll(): Process = apply {
            pending.forEach { disk.log += "prepare: " + describe(it.get(LONG_MS, TimeUnit.MILLISECONDS)) }
            pending.clear()
        }

        fun answer(): Process = apply {
            harness.onUi(::release)
        }

        /** Prepares, and reports whether the callback can be collected once it has run. */
        fun forgets(limitMs: Long): Process = apply {
            val answered = CompletableFuture<PortalRegistry.Outcome>()
            val callback = prepareWeakly(limitMs, answered)
            disk.log += "prepare: " + describe(answered.get(LONG_MS, TimeUnit.MILLISECONDS))
            val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(5)
            while (callback.get() != null && System.nanoTime() < deadline) {
                Runtime.getRuntime().gc()
                Thread.sleep(50)
            }
            disk.log += if (callback.get() == null) "forgotten" else "kept"
        }

        private fun prepareWeakly(limitMs: Long, answered: CompletableFuture<PortalRegistry.Outcome>) = harness.onUi {
            val callback = object : (PortalRegistry.Outcome) -> Unit {
                override fun invoke(outcome: PortalRegistry.Outcome) {
                    answered.complete(outcome)
                }
            }
            registry(limitMs).prepare(identity, HostAccount.NONE, callback)
            WeakReference(callback)
        }

        private fun registry(limitMs: Long = LONG_MS) = PortalRegistry(this, sessions, this, limitMs)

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

        override fun bindings() = disk.bindings.values.toList()

        override fun erasings() = emptySet<Erasing>()

        override fun begin(erasing: Erasing) = true

        override fun end(erasing: Erasing) = true

        override fun supported() = supported

        override fun retire(name: String, refusal: Refusal) = Unit

        override fun retireAccount(key: String, refusal: Refusal) = Unit

        override fun whenPagesAreGone(name: String, then: () -> Unit) = then()

        override fun exists(name: String) = name in profiles

        override fun create(name: String) {
            disk.log += "create"
            profiles += name
            throwAfter("create")
        }

        override fun empty(name: String, done: () -> Unit) {
            disk.log += "empty"
            emptied += done
            if (!silent) Handler(Looper.getMainLooper()).post(::release)
            throwAfter("empty")
        }

        private fun throwAfter(method: String) {
            if (method != throwing) return
            throwing = null
            error("WebView failed")
        }
    }

    private companion object {
        const val OLD_RULE = "worker-src-none/1"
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
