package org.moonpool.android.bridge

import android.annotation.SuppressLint
import android.content.Context
import android.os.SystemClock
import android.system.ErrnoException
import android.system.Os
import android.system.OsConstants
import android.util.Log
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebView
import android.webkit.WebViewClient
import android.webkit.WebViewRenderProcess
import androidx.webkit.ProfileStore
import androidx.webkit.WebViewCompat
import java.io.File
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionStage
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.ExecutionException
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.guest.BridgedPortals
import org.moonpool.android.guest.Preparation
import org.moonpool.android.host.DeviceStorage
import org.moonpool.android.host.HostProviders
import org.moonpool.android.host.MoonpoolHostEngine
import org.moonpool.android.host.StoragePartition
import org.moonpool.android.host.StorageProvider
import org.moonpool.android.http.NativeSessions
import org.moonpool.android.portal.Erasing
import org.moonpool.android.portal.HostAccount
import org.moonpool.android.portal.MiniAppIdentity
import org.moonpool.android.portal.PortalOpening
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.ProfileDirectory
import org.moonpool.android.portal.Refusal
import org.moonpool.android.portal.StoreStage
import org.moonpool.android.portal.StoredBinding
import org.moonpool.android.portal.WebViewProfiles

/**
 * T49: what mini apps have stored, over several processes of the host app, for several accounts, and after an
 * erasing. The collector runs each group of sections in a process of its own and kills it at the end.
 *
 * @param site the service of the fixture
 */
@SuppressLint("RequiresFeature") // The report's feature section requires them.
internal class DurabilityScenarios(harness: Harness, engine: MoonpoolHostEngine, hook: String, private val site: String) :
    PortalScenarios(harness, engine, hook) {
    private val told = CopyOnWriteArrayList<String>()
    private val storage = DeviceStorage(context) { partition, failure ->
        told += "${partition.miniAppId} ${nameOf(partition.account)} ${failure.javaClass.simpleName}"
    }

    /** What an earlier process has left. The library goes on with it at once. */
    private val unfinished = erasings()
    private val library = portals(storage)
    private val values = JSONArray(asset("t42-vectors.json").getJSONArray("values").strings())

    // The first process.

    /** D02: values and names, for an app and an account, while another app and another account have their own. */
    fun values(): JSONObject {
        val a = opened(A, ANNA)
        a.run("for (const [key, value] of __t49.entries(${texts()})) await client.call('storage.set', { key, value });")
        return JSONObject().put("read", a.run(entries())).also { a.close() }
    }

    /** D03: a hundred changes of one entry at once, one deletion, and what this Portal and another one read after them. */
    fun order(): JSONObject {
        val a = opened(A, ANNA)
        val other = opened(A, ANNA)
        val last = a.run(
            """
            const changes = [];
            for (let value = 0; value < 100; value += 1) changes.push(client.call('storage.set', { key: 'order', value }));
            const last = client.call('storage.get', { key: 'order' });
            await Promise.all(changes);
            await client.call('storage.set', { key: 'gone', value: 1 });
            await client.call('storage.delete', { key: 'gone' });
            return (await last).value;
            """,
        )
        return JSONObject().put("last", last).put("other", other.run(get("order"))).put("deleted", other.run(get("gone"))).also {
            a.close()
            other.close()
        }
    }

    /** D04: entries of 1 MiB until there is no room, and what still works then. */
    fun room(): JSONObject {
        val c = opened(C, ANNA)
        val seen = c.run(
            """
            // The key takes 14 octets and the quotation marks two.
            const block = (letter) => letter.repeat((1 << 20) - 16);
            const set = (number, letter) => attempt('storage.set', { key: 'block ' + number, value: block(letter) });
            const letters = async (count) => {
              const found = [];
              for (let number = 0; number < count; number += 1) {
                const { value } = await client.call('storage.get', { key: 'block ' + number });
                found.push(value === null ? null : value === block(value[0]) ? value[0] : 'damaged');
              }
              return found;
            };
            let count = 0;
            let refusal = await set(count, 'a');
            while (refusal.value !== undefined && count < 20) refusal = await set((count += 1), 'a');
            const result = { count, refusal, full: await letters(count + 1) };
            result.small = await attempt('storage.set', { key: 'small', value: 'fits' });
            result.replaced = await set(0, 'b');
            result.deleted = await attempt('storage.delete', { key: 'block 1' });
            result.again = await set(count, 'c');
            result.after = await letters(count + 1);
            result.kept = (await client.call('storage.get', { key: 'small' })).value;
            return result;
            """,
        )
        return JSONObject().put("seen", seen).put("told", JSONArray(told)).also { c.close() }
    }

    /** D05: three apps sign in at the service and leave something in every store. One gets a cookie for ten seconds. */
    fun leave(): JSONObject {
        val report = JSONObject().put("a", visit(A, ANNA)).put("b", visit(B, ANNA)).put("c", visit(C, ANNA))
        val a = opened(A, ANNA)
        a.run("$request await request('soon'); await request('withSoon');")
        a.close()
        return report.put("files", files()).put("at", System.currentTimeMillis())
    }

    // Processes that are killed while a page stores.

    /** D06: the entry that the page of the last process was writing when that was killed. */
    fun counter() = opened(A, ANNA).let { a -> counted(a).also { a.close() } }

    private fun counted(a: Opened) = a.run(
        """
        const { value } = await client.call('storage.get', { key: 'counter' });
        return value && { count: value.count, whole: value.text === __t49.text(value.count) };
        """,
    )

    /** The same, and then the page counts on until the process ends. The log says how far it has got an answer. */
    fun count(): JSONObject {
        val a = opened(A, ANNA)
        val before = counted(a)
        a.page.start(
            """
            $CLIENT
            const { value } = await client.call('storage.get', { key: 'counter' });
            for (let count = (value?.count ?? 0) + 1; ; count += 1) {
              await client.call('storage.set', { key: 'counter', value: { count, text: __t49.text(count) } });
              window.answered = count;
            }
            """,
        )
        thread(name = "MoonpoolCount") {
            while (true) {
                a.page.read("window.answered ?? null")?.let { Log.i("MoonpoolT49", "answered $it") }
                Thread.sleep(10)
            }
        }
        return before
    }

    // A later process, with two accounts.

    /** D02, D03, D05: what is there after the kill. */
    fun kept(): JSONObject {
        val a = opened(A, ANNA)
        val b = opened(B, ANNA)
        val seen = JSONObject().put("read", a.run(entries())).put("order", a.run(get("order")))
            .put("deleted", a.run(get("gone"))).put("other app", b.run(entries()))
        a.close()
        b.close()
        return seen.put("at", System.currentTimeMillis()).put("a", visit(A, ANNA)).put("b", visit(B, ANNA))
    }

    /** D09: while one account has the app open or prepared, it cannot be opened for another. */
    fun taken(): JSONObject {
        fun attempt() = refused(A, BEN)
        val prepared = prepared(A, ANNA)
        val result = JSONObject().put("while prepared", attempt())
        val open = open(prepared)
        open.page.awaitDocument().run("$CLIENT return client.initialize();")
        result.put("while open", attempt()).put("goes on", open.run(get("kept")))
        val neighbour = opened(A, ANNA)
        open.close()
        result.put("while the last one is open", attempt())
        neighbour.close()
        return result.put("endings", JSONArray(endings.toString()))
    }

    /**
     * D16: whether this process has the values of A open while Portals of A come and go beside one of B. The last one ends because
     * the host app closes it, because its page has lost its process, and because the next account comes. Then what was asked for before.
     */
    fun closed(): JSONObject {
        fun use() = opened(A, ANNA).also { it.run(get("kept")) }
        val other = opened(B, ANNA)
        val first = use()
        val second = use()
        val report = JSONObject().put("two", isOpen(A, ANNA))
        first.close()
        settle()
        report.put("one", isOpen(A, ANNA)).put("goes on", second.run(get("kept")))
        second.close()
        report.put("none", staysOpen(A, ANNA))
        val lost = use()
        report.put("again", isOpen(A, ANNA))
        harness.onUi { checkNotNull(lost.webView.webViewRenderProcess) { "no process" }.terminate() }
        report.put("page lost", staysOpen(A, ANNA))
        val last = use()
        val next = Answers()
        harness.onUi {
            // One task, so that the next account is there before the host hears of the end.
            last.bridged.close()
            library.prepare(registration(A, services = listOf(site)), BEN, SCOPES) { next.outcomes += it }
        }
        report.put("next account", staysOpen(A, ANNA))
        awaitAnswer(A, next).let { harness.onUi { (it as Preparation.Ready).portal.close() } }
        other.close()

        val partition = StoragePartition(BUSY, ANNA.key)
        fun last() = storage.get(partition, "last").toCompletableFuture().get(SECONDS, TimeUnit.SECONDS)
        report.put("first", last())
        // The file is open, and most of these wait when it is to be closed.
        val changes = List(500) { storage.set(partition, "last", "$it").toCompletableFuture() }
        storage.release(partition)
        val stored = changes.count { change -> change.handle { _, failure -> failure == null }.get(SECONDS, TimeUnit.SECONDS) }
        report.put("stored", stored).put("released", staysOpen(BUSY, ANNA)).put("last", last())
        storage.eraseApp(BUSY).toCompletableFuture().get(SECONDS, TimeUnit.SECONDS)
        return report
    }

    private fun isOpen(app: String, account: HostAccount): Boolean {
        val own = File("/proc/self/fd")
        return own.list().orEmpty().any {
            try {
                "/${valuesOf(app, account).name}" in Os.readlink("$own/$it")
            } catch (_: ErrnoException) {
                false // It was closed meanwhile.
            }
        }
    }

    /** The runtime, the UI thread and the queue of the file have to get there first. */
    private fun staysOpen(app: String, account: HostAccount): Boolean {
        val end = SystemClock.uptimeMillis() + 5_000
        while (isOpen(app, account)) if (SystemClock.uptimeMillis() < end) Thread.sleep(20) else return true
        return false
    }

    /**
     * D07: whether the process of a page had ended when the library deleted what the page had stored, and how long that
     * was after the end of its Portal. One page stores without pause, and another one also never returns from its script. The host
     * app has destroyed the view of the third one itself, and keeps the process alive with a view of its own.
     */
    fun pagesEnded(): JSONObject {
        val report = JSONObject()
        fun watch(
            what: String,
            account: HostAccount,
            next: HostAccount,
            code: String,
            leave: (Opened, WebViewRenderProcess) -> Unit = { _, _ -> },
        ) {
            val opened = opened(A, account)
            opened.page.read("($code, null)")
            settle()
            val process = harness.onUi { checkNotNull(opened.webView.webViewRenderProcess) { "no process" } }
            leave(opened, process)
            val closed = SystemClock.uptimeMillis()
            opened.close()
            val watched = object : Profiles() {
                override fun empty(name: String, done: () -> Unit) {
                    // It answers whether there was still a process to end.
                    report.put(what, JSONObject().put("gone", !process.terminate()).put("waited", SystemClock.uptimeMillis() - closed))
                    super.empty(name, done)
                }
            }
            val portals = BridgedPortals(context, engine, PortalWeb(PortalRegistry(store, web.sessions, watched)), storage)
            val prepared = ready(registration(A, services = listOf(site)), SCOPES, HostProviders(storage = storage), portals, next)
            harness.onUi { prepared.close() }
        }
        watch("stores", ANNA, BEN, "__t49.leaveWithoutPause('${markOf("anna")}')")
        watch("hangs", BEN, ANNA, "__t49.storeAndHang()")
        var own: WebView? = null
        watch("left alive", ANNA, BEN, "__t49.leaveWithoutPause('${markOf("anna")}')") { opened, process ->
            harness.onUi {
                own = WebView(context).also {
                    WebViewCompat.setProfile(it, MiniAppIdentity.of(A).profileName)
                    it.webViewClient = object : WebViewClient() {
                        override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail) = true
                    }
                    it.loadData("", "text/html", null)
                }
            }
            poll("a second view in the process") { harness.onUi { true.takeIf { own!!.webViewRenderProcess === process } } }
            harness.onUi { opened.webView.destroy() }
        }
        harness.onUi { own!!.destroy() }
        return report
    }

    /** D07: a page that stores without pause until its Portal closes, and the next account at once. */
    fun change(): JSONObject {
        val a = opened(A, ANNA)
        a.run("__t49.leaveWithoutPause('${markOf("anna")}');")
        poll("a page that stores") { (a.page.read("__t49.rounds") as? Int)?.takeIf { it >= 3 } }
        a.close()
        val ben = opened(A, BEN)
        val atOnce = ben.run("return __t49.look();")
        Thread.sleep(1_000)
        val later = ben.run("return __t49.look();")
        ben.close()
        return JSONObject().put("atOnce", atOnce).put("later", later).put("ben", visit(A, BEN)).put("ben again", visit(A, BEN))
            .put("anna", visit(A, ANNA)).put("nobody", visit(A, HostAccount.NONE)).put("named none", visit(A, HostAccount.named("none")))
            .put("anna again", visit(A, ANNA))
    }

    /** D10: the process ends while the data of one account is being deleted for the next. */
    fun changeHalted() = halted { refused(A, BEN, it) }

    /** D10: and the next process. */
    fun changeResumed() = JSONObject().put("record", record(A)).put("files", files()).put("unprepared", openedDirectly(A, ANNA))
        .put("anna", visit(A, ANNA)).put("ben", visit(A, BEN))

    // Erasing.

    /** D11: all data of one app, with a Portal that is open, one that is prepared and one that is being prepared. */
    fun app(): JSONObject {
        val open = opened(A, BEN)
        val prepared = prepared(A, BEN)
        val other = opened(B, ANNA)
        val before = endings.length()
        val result = erasedWhilePreparing(Erasing.App(A), A, BEN)
        settle()
        return result.put("endings", JSONArray(List(endings.length() - before) { endings[before + it] }))
            .put("open", harness.onUi { JSONObject().put("destroyed", open.webView.destroyed).put("retiredBy", open.bridged.portal?.retiredBy?.name) })
            .put("prepared", refusal(prepared::open))
            .put("other app", other.run(get("kept"))).put("files", files()).put("record", record(A))
            .also { other.close() }
            .put("anna", visit(A, ANNA)).put("ben", visit(A, BEN)).put("b", visit(B, ANNA))
    }

    /** What becomes of a preparation that has just begun when the host app erases something. */
    private fun erasedWhilePreparing(erasing: Erasing, app: String, account: HostAccount): JSONObject {
        val preparing = Answers()
        val erased = CompletableFuture<Refusal?>()
        harness.onUi {
            // One task, so that the preparation has no time to end.
            library.prepare(registration(app, services = listOf(site)), account, SCOPES) { preparing.outcomes += it }
            library.erase(erasing) { erased.complete(it) }
        }
        val result = JSONObject().put("result", name(erased.get(SECONDS, TimeUnit.SECONDS)))
        awaitAnswer(app, preparing)
        return result.put("preparing", described(preparing))
    }

    /**
     * D11: all data of one account, while one app is open for it, another is being prepared for it and still has the
     * data of somebody else, and a third is open for somebody else.
     */
    fun account(): JSONObject {
        val theirs = opened(B, ANNA)
        val other = opened(A, BEN)
        val used = visit(C, BEN)
        val before = endings.length()
        val result = erasedWhilePreparing(Erasing.Account(ANNA), C, ANNA).put("c for ben", used)
        settle()
        result.put("endings", JSONArray(List(endings.length() - before) { endings[before + it] }))
            .put("theirs", harness.onUi { theirs.webView.destroyed }).put("goes on", other.run(get("kept"))).put("files", files())
        other.close()
        return result.put("a for ben", visit(A, BEN)).put("a", visit(A, ANNA)).put("b", visit(B, ANNA)).put("c", visit(C, ANNA))
    }

    /**
     * D04: the device is full, before this process has used any file. SQLite says so in another way for a file that was closed, for
     * one that was in use when its process was killed, and for a new one. It cannot even read a file without room beside it.
     */
    fun fullDevice(): JSONObject {
        fun outcome(stage: CompletionStage<*>) = try {
            stage.toCompletableFuture().get(SECONDS, TimeUnit.SECONDS).let { if (it is String) it else "done" }
        } catch (failure: ExecutionException) {
            checkNotNull(failure.cause).javaClass.simpleName
        }

        fun steps() = JSONObject().apply {
            for ((what, app) in listOf("closed" to C, "killed" to A, "new" to BUSY)) {
                val partition = StoragePartition(app, ANNA.key)
                put("$what: get", outcome(storage.get(partition, "kept")))
                put("$what: set", outcome(storage.set(partition, "more", "1"))).put("$what: delete", outcome(storage.delete(partition, "more")))
            }
        }
        // SQLite makes this file when it opens the values. The process that was killed while A used them has left it.
        check(File("${valuesOf(A, ANNA)}-shm").delete()) { "no values that were in use" }
        val filler = File(context.filesDir, "filler")
        val opened = Os.open(filler.path, OsConstants.O_CREAT or OsConstants.O_RDWR, OsConstants.S_IRUSR or OsConstants.S_IWUSR)
        val report = JSONObject()
        try {
            var size = 0L
            var step = 1L shl 32
            while (step >= 4096) {
                try {
                    Os.posix_fallocate(opened, size, step)
                    size += step
                } catch (_: ErrnoException) {
                    step /= 2
                }
            }
            report.put("full", steps())
        } finally {
            Os.close(opened)
            filler.delete()
        }
        report.put("room again", steps()).put("told", JSONArray(told))
        storage.eraseApp(BUSY).toCompletableFuture().get(SECONDS, TimeUnit.SECONDS)
        return report
    }

    /** D11: a mini app has asked for changes without pause when its data is erased. They are not carried out first. */
    fun backlog(): JSONObject {
        val partition = StoragePartition(BUSY, ANNA.key)
        val changes = List(5_000) { storage.set(partition, "k$it", "1").toCompletableFuture() }
        val erased = storage.eraseApp(BUSY).toCompletableFuture()
        erased.get(SECONDS, TimeUnit.SECONDS)
        val report = JSONObject().put("answered", changes.count { it.isDone }).put("refused", changes.count { it.isCompletedExceptionally })
            .put("told", told.size).put("files", JSONArray(directory("values").list().orEmpty().filter { it.startsWith(NativeSessions.fileName(BUSY)) }))
        fun stored(key: String) = storage.get(partition, key).toCompletableFuture().get(SECONDS, TimeUnit.SECONDS) ?: JSONObject.NULL
        report.put("first", stored("k0"))
        storage.set(partition, "next", "2").toCompletableFuture().get(SECONDS, TimeUnit.SECONDS)
        report.put("next", stored("next"))
        storage.eraseApp(BUSY).toCompletableFuture().get(SECONDS, TimeUnit.SECONDS)
        return report
    }

    /** D11: the store of one app never gets empty. The other app of the account ends at once, and does not wait for it. */
    fun stuck(): JSONObject {
        val open = opened(B, ANNA)
        val stuck = object : Profiles() {
            override fun empty(name: String, done: () -> Unit) {
                if (name != MiniAppIdentity.of(A).profileName) super.empty(name, done)
            }
        }
        val portals = BridgedPortals(context, engine, PortalWeb(PortalRegistry(store, web.sessions, stuck, limitMs = 2_000)), storage)
        val ended = CompletableFuture<Refusal?>()
        val report = JSONObject()
        harness.onUi {
            portals.erase(Erasing.Account(ANNA)) { ended.complete(it) }
            report.put("ended at once", open.webView.destroyed)
        }
        val ben = open(ready(registration(B, services = listOf(site)), SCOPES, HostProviders(storage = storage), portals, BEN))
        ben.page.awaitDocument()
        report.put("b for ben", ben.page.run("return __t49.look();"))
        ben.close()
        return report.put("result", name(ended.get(SECONDS, TimeUnit.SECONDS))).put("a for ben", refused(A, BEN, portals))
            .put("b for anna", refused(B, ANNA, portals)).put("unfinished", erasings())
    }

    /** D12: the values cannot be deleted at first. Nothing opens before a second attempt has succeeded. */
    fun failing(): JSONObject {
        var fails = true
        val faulty = object : StorageProvider by storage {
            override fun eraseApp(miniAppId: String): CompletionStage<*> =
                if (fails) CompletableFuture.failedFuture<Unit>(IllegalStateException("no")) else storage.eraseApp(miniAppId)
        }
        val portals = BridgedPortals(context, engine, web, faulty)
        val result = JSONObject().put("result", name(erase(portals, Erasing.App(A)))).put("unfinished", erasings())
            .put("directly", openedDirectly(A, ANNA))
            .put("prepared", refused(A, ANNA, portals)).put("still", erasings())
        fails = false
        val answers = begin(registration(A, services = listOf(site)), SCOPES, HostProviders(storage = storage), portals, ANNA)
        awaitAnswer(A, answers)
        return result.put("then", described(answers)).put("left", erasings()).put("anna", visit(A, ANNA))
    }

    /** D13: the process ends while an app is being erased. */
    fun eraseHalted() = halted { name(erase(it, Erasing.App(A))) }.put("unfinished", erasings())

    /** D13: the next process ends it without being asked, and only then is anything opened. */
    fun eraseResumed(): JSONObject {
        poll("the end of the erasing") { true.takeIf { store.erasings().isEmpty() } }
        return JSONObject().put("unfinished", unfinished).put("files", files()).put("record", record(A))
            .put("anna", visit(A, ANNA)).put("b", visit(B, ANNA))
    }

    // Data that is damaged or lost.

    /** D14: the file with the values of one app and the one with its cookies, before this process has used them. */
    fun damaged(): JSONObject {
        val values = valuesOf(C, ANNA)
        val log = File("$values-wal")
        val cookies = File(directory("cookies"), NativeSessions.fileName(C))
        val damage = ByteArray(values.length().toInt()) { 'x'.code.toByte() }
        for (file in listOf(values, log, cookies)) if (file.exists()) file.writeBytes(damage)
        val c = opened(C, ANNA)
        val other = opened(B, ANNA)
        val seen = c.run(
            """
            const request = (step) => attempt('http.request', { url: '$site/shop/?case=T49&step=' + step, method: 'GET', credentials: 'include' });
            return {
              get: await attempt('storage.get', { key: 'kept' }),
              set: await attempt('storage.set', { key: 'kept', value: 1 }),
              delete: await attempt('storage.delete', { key: 'kept' }),
              request: await request('never'),
              cookies: await attempt('cookies.get', { url: '$site/' }),
              reset: await attempt('http.resetSession', {}),
              requestAfterReset: (await request('afterReset')).value?.status,
            };
            """,
        )
        val report = JSONObject().put("seen", seen).put("told", JSONArray(told)).put("other app", other.run(get("kept")))
            .put("octets", damage.size).put("left as it was", values.readBytes().contentEquals(damage))
        c.close()
        other.close()
        return report.put("erased", name(erase(library, Erasing.App(C)))).put("c", visit(C, ANNA)).put("c again", visit(C, ANNA))
    }

    /** For D15: an app whose store is lost before the next process has touched it. WebView deletes none that is in use. */
    fun leaveForLater() = visit(LOST, ANNA)

    fun loseStore(): JSONObject {
        val record = checkNotNull(store.bindingFor(LOST)) { "no record" }
        // As if a later process than the first had found the Profile.
        check(store.record(record.copy(stage = StoreStage.CONFIRMED)))
        return JSONObject().put("deleted", harness.onUi { ProfileStore.getInstance().deleteProfile(record.profileName) })
    }

    /** D15: every refusal that would last for ever, and the same app after an erasing. */
    fun repairs() = JSONObject().apply {
        put("store lost", repaired(LOST))
        for ((what, damage) in damages) {
            damage(checkNotNull(store.bindingFor(C)))
            put(what, repaired(C))
        }
    }

    private val damages = linkedMapOf<String, (StoredBinding) -> Unit>(
        "record lost" to {
            val records = context.getSharedPreferences("moonpool-portal-registrations", Context.MODE_PRIVATE)
            check(records.edit().remove("app/${it.id}").remove("profile/${it.profileName}").commit())
        },
        "record of another origin" to { check(store.record(it.copy(origin = "https://mp-other.invalid"))) },
        "store of another rule" to { check(store.record(it.copy(eligibility = "worker-src-none/1"))) },
        "cookie in the browser store" to {
            val stored = CompletableFuture<Boolean>()
            harness.onUi {
                ProfileStore.getInstance().getProfile(it.profileName)!!.cookieManager.setCookie(it.origin, "stray=1; Secure") { stored.complete(it) }
            }
            check(stored.get(SECONDS, TimeUnit.SECONDS)) { "no cookie" }
        },
    )

    private fun repaired(app: String) = JSONObject().put("refused", refused(app, ANNA))
        .put("erased", name(erase(library, Erasing.App(app)))).put("then", visit(app, ANNA))

    // What the sections share.

    private fun prepared(app: String, account: HostAccount) =
        ready(registration(app, services = listOf(site)), SCOPES, HostProviders(storage = storage), library, account)

    private fun opened(app: String, account: HostAccount) =
        open(prepared(app, account)).also { it.page.awaitDocument().run("$CLIENT return client.initialize();") }

    private fun Opened.run(code: String) = page.run("$CLIENT $code")

    /** Why the app does not open for [account], neither at the preparation nor after it. */
    private fun refused(app: String, account: HostAccount, portals: BridgedPortals = library): String {
        val answers = begin(registration(app, services = listOf(site)), SCOPES, HostProviders(storage = storage), portals, account)
        return when (val answer = awaitAnswer(app, answers)) {
            is Preparation.Refused -> answer.refusal.name
            is Preparation.Ready -> refusal(answer.portal::open)
        }
    }

    private fun refusal(open: (WebView) -> PortalOpening) = harness.onUi {
        val webView = WebView(context)
        val opening = open(webView)
        webView.destroy()
        (opening as? PortalOpening.Refused)?.refusal?.name ?: "OPENED"
    }

    /**
     * What a guest finds of its own: in the browser store, among its values and in its native session. The fixture has
     * the cookies that the request carried. Then it leaves the name of its account in each of them.
     */
    private fun visit(app: String, account: HostAccount): JSONObject {
        val name = nameOf(account.key)
        val portal = opened(app, account)
        val found = portal.run(
            """
            $request
            const found = {
              browser: await __t49.look(),
              value: (await client.call('storage.get', { key: 'kept' })).value,
              status: (await request('look')).status,
            };
            await __t49.leave('${markOf(name)}');
            await client.call('storage.set', { key: 'kept', value: '$name' });
            await request('signIn-$name');
            await request('signedIn');
            return found;
            """,
        )
        portal.close()
        return found
    }

    /** Without a preparation, as a host must not do it. */
    private fun openedDirectly(app: String, account: HostAccount) = refusal { web.open(it, registration(app), account) }

    private fun erase(portals: BridgedPortals, erasing: Erasing): Refusal? {
        val answer = CompletableFuture<Refusal?>()
        harness.onUi { portals.erase(erasing) { answer.complete(it) } }
        return answer.get(SECONDS, TimeUnit.SECONDS)
    }

    /** Does [work] with a WebView that never says that a store is empty, as if the process ended before. */
    private fun halted(work: (BridgedPortals) -> Any): JSONObject {
        val silent = object : Profiles() {
            override fun empty(name: String, done: () -> Unit) = Unit
        }
        val portals = BridgedPortals(context, engine, PortalWeb(PortalRegistry(store, web.sessions, silent, limitMs = 1_500)), storage)
        return JSONObject().put("result", work(portals)).put("record", record(A))
    }

    private fun record(app: String) = store.bindingFor(app)?.let { "${it.stage} ${it.account?.let(::nameOf)}" } ?: JSONObject.NULL

    private fun erasings() = JSONArray(store.erasings().map { if (it is Erasing.App) it.id else "an account" })

    private fun name(refusal: Refusal?): Any = refusal?.name ?: JSONObject.NULL

    private fun directory(name: String) = File(context.noBackupFilesDir, "moonpool/$name")

    private fun valuesOf(app: String, account: HostAccount) =
        File(directory("values"), "${NativeSessions.fileName(app)}-${NativeSessions.fileName(account.key)}.db")

    /** The names of all files that the library has. */
    private fun files() = JSONObject().apply {
        for (name in listOf("values", "cookies")) put(name, JSONArray(directory(name).list().orEmpty().sorted()))
    }

    private fun get(key: String) = "return (await client.call('storage.get', { key: '$key' })).value;"

    private fun texts() = asciiJson(values.toString())

    /** Page code: digests of what is stored under the names of `__t49.entries`. */
    private fun entries() = """
        const digests = [];
        for (const [key] of __t49.entries(${texts()})) {
          const { value } = await client.call('storage.get', { key });
          digests.push(value === null ? null : await __t40.digest(Object.is(value, -0) ? '-0' : JSON.stringify(value)));
        }
        return digests;
        """

    /** Page code: asks the service of the fixture with the cookies of the app. */
    private val request = "const request = (step) => client.call('http.request', " +
        "{ url: '$site/shop/?case=T49&step=' + step, method: 'GET', credentials: 'include' });"

    /** WebView's own, for a test that changes one member. */
    private abstract class Profiles : ProfileDirectory() {
        override fun supported() = WebViewProfiles.supported()

        override fun exists(name: String) = WebViewProfiles.exists(name)

        override fun create(name: String) = WebViewProfiles.create(name)

        override fun retire(name: String, refusal: Refusal) = WebViewProfiles.retire(name, refusal)

        override fun retireAccount(key: String, refusal: Refusal) = WebViewProfiles.retireAccount(key, refusal)

        override fun whenPagesAreGone(name: String, then: () -> Unit) = WebViewProfiles.whenPagesAreGone(name, then)

        override fun empty(name: String, done: () -> Unit) = WebViewProfiles.empty(name, done)
    }

    private companion object {
        const val A = "com.example.kept.a"
        const val B = "com.example.kept.b"
        const val C = "com.example.kept.c"
        const val LOST = "com.example.kept.lost"
        const val BUSY = "com.example.kept.busy"
        val ANNA = HostAccount.named("anna")
        val BEN = HostAccount.named("ben")
        val SCOPES = granting(listOf("storage", "http", "cookies"))
        const val SECONDS = 30L

        /** What a page leaves in the browser store. The runner looks for it on the disk. */
        fun markOf(name: String) = NativeSessions.fileName("mark of $name").take(16)

        fun nameOf(account: String) = mapOf(
            ANNA.key to "anna", BEN.key to "ben", HostAccount.NONE.key to "nobody", HostAccount.named("none").key to "none", "" to "empty",
        ).getValue(account)
    }
}
