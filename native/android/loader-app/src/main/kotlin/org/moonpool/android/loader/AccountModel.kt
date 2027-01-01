package org.moonpool.android.loader

import android.os.Handler
import android.os.Looper
import java.io.File
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionStage
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.http.NativeServices
import org.moonpool.android.http.NativeSessions
import org.moonpool.android.http.PublicSuffixList
import org.moonpool.android.http.ServiceOrigins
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
 * L28: accounts and erasing in the registry, against records, Profiles and values in memory and the real files
 * of the native sessions. Each change runs once to its end, and what a process would leave is copied after
 * every step of it. Then a new process opens the app from each copy, once for every account, and tells what
 * its guest finds there. After that each step fails once.
 */
internal class AccountModel(private val harness: Harness) {
    private val folder = File(harness.context.cacheDir, "account-model").apply { deleteRecursively() }
    private val publicSuffixes = lazy {
        PublicSuffixList.of(harness.context.assets.open(PublicSuffixList.ASSET).use { it.readBytes() })
    }
    private val main = Handler(Looper.getMainLooper())
    private var worlds = 0

    fun execute(): JSONObject = JSONObject()
        .put("first", scenario(::untouched, NEW) { prepare(NEW, ANNA) })
        .put("change", scenario(::used, A) { prepare(A, BEN) })
        .put("unknown", scenario(::unnamed, A) { prepare(A, ANNA) })
        .put("app", scenario(::used, A, B) { erase(Erasing.App(A)) })
        .put("account", scenario(::used, A, B) { erase(Erasing.Account(ANNA)) })
        .put("unregistered", scenario(::untouched, NEW) { erase(Erasing.App(NEW)) })
        .put("together", together())
        .put("concerned", concerned())
        .also { folder.deleteRecursively() }

    /** Another app has left a Profile that WebView has forgotten. */
    private fun untouched() = World().apply { forgotten += STRANGER }

    /** Anna has used two apps, and Ben one of them before her. The third is Ben's. */
    private fun used() = World().apply {
        for ((app, account) in listOf(A to ANNA, B to ANNA, OTHER to BEN)) {
            val process = Process(this)
            process.open(app, account)
            values[app to account.key] = nameOf(account.key)
        }
        values[A to BEN.key] = nameOf(BEN.key)
    }

    /** The same, with the records of a version of the library that knew no accounts. */
    private fun unnamed() = used().apply { bindings.replaceAll { _, binding -> binding.copy(account = null) } }

    /** Does [change] on a copy of the world of [begin], and opens [apps] after each of its steps. */
    private fun scenario(begin: () -> World, vararg apps: String, change: Process.() -> CompletableFuture<Refusal?>): JSONObject {
        val start = begin()
        val left = arrayListOf("start" to start.copy())
        val whole = Process(start.copy(), after = { step, world -> left += step to world.copy() })
        val result = whole.change().get(SECONDS, TimeUnit.SECONDS)
        val afterwards = left.flatMap { (step, world) ->
            listOf(false, true).map { forgets ->
                visits(apps) { Process(world.copy(forgets)) }.put("after", step).put("forgotten", forgets)
            }
        }
        val failures = whole.fallible.map { step ->
            val process = { Process(start.copy(), failing = step) }
            val refusal = process().run { change().get(SECONDS, TimeUnit.SECONDS) }
            visits(apps) { process().apply { change().get(SECONDS, TimeUnit.SECONDS) } }
                .put("step", step).put("result", refusal?.name ?: JSONObject.NULL)
        }
        return JSONObject().put("log", JSONArray(whole.log)).put("result", result?.name ?: JSONObject.NULL)
            .put("afterwards", JSONArray(afterwards)).put("failures", JSONArray(failures))
            .put("blocked", blocked(start, apps, change))
    }

    /** The file with the cookies can neither be replaced nor deleted at first. */
    private fun blocked(start: World, apps: Array<out String>, change: Process.() -> CompletableFuture<Refusal?>): JSONObject {
        fun process() = Process(start.copy()).apply { block(apps.first()) }
        val refusal = process().run { change().get(SECONDS, TimeUnit.SECONDS) }
        val still = visits(apps) { process().apply { change().get(SECONDS, TimeUnit.SECONDS) } }
        val later = visits(apps) {
            process().apply {
                change().get(SECONDS, TimeUnit.SECONDS)
                unblock(apps.first())
            }
        }
        return JSONObject().put("result", refusal?.name ?: JSONObject.NULL).put("still", still).put("later", later)
    }

    /** What a guest finds in each of [apps] for each account, every time in a [process] of its own. */
    private fun visits(apps: Array<out String>, process: () -> Process) = JSONObject().apply {
        for (app in apps) for (account in listOf(ANNA, BEN)) put("$app ${nameOf(account.key)}", process().open(app, account))
    }

    /** Several of them at once: what each caller hears, and in which order the work is done. */
    private fun together(): JSONObject {
        fun case(steps: Process.() -> Unit) = JSONArray(Process(used()).apply(steps).log)
        return JSONObject()
            .put("opened while erased", case {
                hold()
                hear("erase", erase(Erasing.App(A)))
                hear("open", prepare(A, ANNA))
                hear("other app", prepare(OTHER, BEN)).get(SECONDS, TimeUnit.SECONDS)
                release()
            })
            .put("erased while prepared", case {
                hold()
                hear("open", prepare(A, BEN))
                hear("erase", erase(Erasing.App(A)))
                release()
            })
            .put("two at once", case {
                hold()
                hear("app", erase(Erasing.App(A)))
                hear("account", erase(Erasing.Account(ANNA)))
                hear("app again", erase(Erasing.App(A)))
                release()
            })
            .put("one app takes long", case {
                hold()
                hear("account", erase(Erasing.Account(ANNA)))
                release(B, hear("open", prepare(B, BEN)))
                log += "bind anna: " + bind(B, ANNA)
                release()
            })
            .put("another account", case {
                hold()
                hear("given up", prepare(A, BEN, SHORT_MS)).get(SECONDS, TimeUnit.SECONDS)
                hear("open", prepare(A, ANNA))
                release()
            })
            .put("late", case {
                hold()
                hear("erase", erase(Erasing.App(A), SHORT_MS)).get(SECONDS, TimeUnit.SECONDS)
                log += "bind: " + bind(A, ANNA)
                release()
                log += "bind: " + bind(A, ANNA)
            })
    }

    /** An erasing for Anna that does not end: which app is closed for whom. */
    private fun concerned(): JSONObject {
        val process = Process(used(), failing = "values")
        process.erase(Erasing.Account(ANNA)).get(SECONDS, TimeUnit.SECONDS)
        return JSONObject().apply {
            for (app in listOf(A, B, OTHER, NEW)) for (account in listOf(ANNA, BEN)) {
                put("$app ${nameOf(account.key)}", process.bind(app, account))
            }
        }
    }

    /** Everything that outlives a process. What a guest leaves is the name of its account. */
    private inner class World {
        val bindings = LinkedHashMap<String, StoredBinding>()
        val owners = HashMap<String, String>()
        val erasings = LinkedHashSet<Erasing>()
        val profiles = LinkedHashMap<String, String?>()

        /** What is in the directories of Profiles that WebView has forgotten. The next new Profile gets the first. */
        val forgotten = ArrayDeque<String>()
        val values = HashMap<Pair<String, String>, String>()
        val cookies = File(folder, "${worlds++}").apply { check(mkdirs()) }

        /** With [forgets], WebView has not written down any of its Profiles that no record calls confirmed. */
        fun copy(forgets: Boolean = false) = World().also { copy ->
            copy.bindings += bindings
            copy.owners += owners
            copy.erasings += erasings
            copy.values += values
            copy.forgotten += forgotten
            for ((name, content) in profiles) {
                if (forgets && bindings[owners[name]]?.stage != StoreStage.CONFIRMED) {
                    content?.let(copy.forgotten::add)
                } else {
                    copy.profiles[name] = content
                }
            }
            for (file in cookies.listFiles().orEmpty()) runCatching { file.copyRecursively(File(copy.cookies, file.name)) }
        }
    }

    /** One process of the host app. The first step with the name [failing] fails, and [after] hears of every other. */
    private inner class Process(
        val world: World,
        private var failing: String? = null,
        private val after: (String, World) -> Unit = { _, _ -> },
    ) : ProfileDirectory(), RegistrationStore {
        val log = ArrayList<String>()

        /** The steps so far that can fail. */
        val fallible = LinkedHashSet<String>()
        private val sessions = NativeSessions(publicSuffixes, world.cookies)
        private val hearing = ArrayList<CompletableFuture<*>>()
        private var held: ArrayList<Pair<String, () -> Unit>>? = null

        private fun registry(limitMs: Long = LONG_MS) = PortalRegistry(this, sessions, this, limitMs)

        fun bind(app: String, account: HostAccount) = harness.onUi { describe(registry().bind(MiniAppIdentity.of(app), account)) }

        fun prepare(app: String, account: HostAccount, limitMs: Long = LONG_MS) = CompletableFuture<Refusal?>().also { answer ->
            harness.onUi {
                registry(limitMs).prepare(MiniAppIdentity.of(app), account) { answer.complete((it as? PortalRegistry.Outcome.Refused)?.refusal) }
            }
        }

        fun erase(erasing: Erasing, limitMs: Long = LONG_MS) = CompletableFuture<Refusal?>().also { answer ->
            harness.onUi { registry(limitMs).erase(erasing, { eraseValues(erasing) }, answer::complete) }
        }

        /** As [org.moonpool.android.guest.BridgedPortals] does it: what is unfinished first. The guest looks, and leaves its own. */
        fun open(app: String, account: HostAccount): JSONObject {
            harness.onUi { registry().resume(::eraseValues) }
            prepare(app, account).get(SECONDS, TimeUnit.SECONDS)?.let { return JSONObject().put("refused", it.name) }
            val name = nameOf(account.key)
            val profile = MiniAppIdentity.of(app).profileName
            val services = NativeServices(sessions.of(app), checkNotNull(ServiceOrigins.of(listOf(SITE))))
            fun call(method: String, params: JSONObject): JSONObject {
                val call = services.take(method, params.put("url", "$SITE/").toString(), null) { true }
                call.begin()
                return JSONObject(call.outcome.get(SECONDS, TimeUnit.SECONDS).single().toString())
            }
            val signedIn = call("cookies.get", JSONObject()).getJSONObject("result").getJSONArray("cookies")
            val found = JSONObject().put("browser", world.profiles[profile] ?: JSONObject.NULL)
                .put("session", signedIn.optJSONObject(0)?.getString("value") ?: JSONObject.NULL)
                .put("values", world.values[app to account.key] ?: JSONObject.NULL)
            world.profiles[profile] = name
            call("cookies.set", JSONObject().put("name", "who").put("value", name).put("path", "/").put("maxAge", 86_400))
            return found
        }

        /** Nothing can replace or delete the file with the cookies of [app]. */
        fun block(app: String) {
            val file = File(world.cookies, NativeSessions.fileName(app))
            file.delete()
            check(File(file, "something").mkdirs())
        }

        fun unblock(app: String) = check(File(world.cookies, NativeSessions.fileName(app)).deleteRecursively())

        /** From here on WebView empties nothing before [release]. */
        fun hold() {
            held = ArrayList()
        }

        /** Lets go of the work one by one, until everybody has heard. */
        fun release() {
            letGo({ true }) { hearing.all { it.isDone } && world.erasings.isEmpty() }
            harness.onUi { held = null }
        }

        /** Lets go of the work for one app only, until [answer] is there. */
        fun release(app: String, answer: CompletableFuture<*>) = letGo({ it == short(app) }) { answer.isDone }

        private fun letGo(which: (String) -> Boolean, enough: () -> Boolean) {
            val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(SECONDS)
            while (true) {
                val next = harness.onUi { held!!.find { which(it.first) }?.also { held!!.remove(it) }?.also { it.second() } }
                if (next == null && enough()) break
                check(System.nanoTime() < deadline) { "nobody heard" }
                if (next == null) Thread.sleep(5)
            }
        }

        /** Writes down when the caller [who] hears its [answer], and what. */
        fun hear(who: String, answer: CompletableFuture<Refusal?>): CompletableFuture<*> =
            answer.thenAccept { log += "$who: ${it?.name ?: "done"}" }.also { hearing += it }

        private fun step(name: String, canFail: Boolean = true, work: () -> Unit): Boolean {
            if (canFail) fallible += name
            if (name == failing) {
                failing = null
                return false
            }
            work()
            log += name
            after(name, world)
            return true
        }

        private fun eraseValues(erasing: Erasing): CompletionStage<*> {
            val worked = step("values") {
                world.values.keys.removeIf { (app, key) ->
                    when (erasing) {
                        is Erasing.App -> app == erasing.id
                        is Erasing.Account -> key == erasing.key
                    }
                }
            }
            return if (worked) CompletableFuture.completedFuture(null) else CompletableFuture.failedFuture<Unit>(IllegalStateException("no"))
        }

        override fun bindingFor(id: String) = world.bindings[id]

        override fun ownerOf(profileName: String) = world.owners[profileName]

        override fun bindings() = world.bindings.values.toList()

        override fun record(binding: StoredBinding) = step("${binding.stage} ${short(binding.id)} ${nameOf(binding.account)}") { put(binding) }

        private fun put(binding: StoredBinding) {
            world.bindings[binding.id] = binding
            world.owners[binding.profileName] = binding.id
        }

        override fun erasings() = world.erasings.toSet()

        override fun begin(erasing: Erasing) = step("begin ${described(erasing)}") { world.erasings += erasing }

        override fun end(erasing: Erasing) = step("end ${described(erasing)}") { world.erasings -= erasing }

        override fun supported() = true

        override fun exists(name: String) = name in world.profiles

        override fun create(name: String) {
            check(step("create ${of(name)}") { world.profiles[name] = world.forgotten.removeFirstOrNull() }) { "WebView failed" }
        }

        override fun retire(name: String, refusal: Refusal) {
            step("retire ${of(name)} $refusal", canFail = false) {}
        }

        override fun retireAccount(key: String, refusal: Refusal) {
            step("retire all of ${nameOf(key)} $refusal", canFail = false) {}
        }

        override fun whenPagesAreGone(name: String, then: () -> Unit) {
            step("pages gone ${of(name)}", canFail = false) {}
            then()
        }

        override fun empty(name: String, done: () -> Unit) {
            val work = {
                check(step("empty ${of(name)}") { world.profiles[name] = null }) { "WebView failed" }
                main.post(done)
                Unit
            }
            held?.add(of(name) to work) ?: work()
        }

        /** Which app has this Profile. A test knows it, WebView does not. */
        private fun of(profileName: String) = short(APPS.first { MiniAppIdentity.of(it).profileName == profileName })
    }

    private companion object {
        const val A = "com.example.model.a"
        const val B = "com.example.model.b"
        const val OTHER = "com.example.model.other"
        const val NEW = "com.example.model.new"
        val APPS = listOf(A, B, OTHER, NEW)
        val ANNA = HostAccount.named("anna")
        val BEN = HostAccount.named("ben")
        const val STRANGER = "stranger"
        const val SITE = "https://shop.example"
        const val SECONDS = 20L
        const val LONG_MS = 20_000L
        const val SHORT_MS = 200L

        fun nameOf(account: String?) = when (account) {
            null -> "unknown"
            StoredBinding.NOBODY -> "nobody"
            ANNA.key -> "anna"
            BEN.key -> "ben"
            else -> error("another account")
        }

        fun short(app: String) = app.substringAfterLast('.')

        fun described(erasing: Erasing) = when (erasing) {
            is Erasing.App -> short(erasing.id)
            is Erasing.Account -> nameOf(erasing.key)
        }

        fun describe(outcome: PortalRegistry.Outcome) = when (outcome) {
            is PortalRegistry.Outcome.Bound -> "BOUND"
            is PortalRegistry.Outcome.Refused -> outcome.refusal.name
        }
    }
}
