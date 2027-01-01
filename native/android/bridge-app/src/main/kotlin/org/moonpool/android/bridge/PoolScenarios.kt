package org.moonpool.android.bridge

import android.annotation.SuppressLint
import android.content.ComponentCallbacks2
import android.content.res.Configuration
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.guest.BridgedPortals
import org.moonpool.android.guest.GuestChannel
import org.moonpool.android.host.LifecycleState
import org.moonpool.android.host.MoonpoolHostEngine
import org.moonpool.android.host.PortalHostRuntime
import org.moonpool.android.portal.OpenPortals
import org.moonpool.android.portal.PortalWeb

/**
 * T54: how many Portals stay open, and which of them end for others or when memory is short (ADR 0060).
 *
 * The system's warnings come from the system itself. An app cannot send them, and neither can it read how soon the
 * system would end its processes, so run_t54.py does both ([Harness.ask]).
 */
@SuppressLint("RequiresFeature") // The report's feature section requires all of them.
internal class PoolScenarios(harness: Harness, engine: MoonpoolHostEngine, hook: String) :
    PortalScenarios(harness, engine, hook) {

    /** What the hosts of all Portals have heard, in this order. UI thread. */
    private val ends = ArrayList<String>()

    /** UI thread: the host is just opening, showing or hiding a Portal. */
    private var isCalling = false

    private fun <T> host(step: () -> T): T = harness.onUi {
        isCalling = true
        try {
            step()
        } finally {
            isCalling = false
        }
    }

    /** One bridged Portal that is called [name] here. */
    private inner class Kept(val name: String, app: String = A, hiddenAtOnce: Boolean = false) {
        private val web = PortalWeb(registry()) { _, refusal -> ends += if (isCalling) "$name $refusal too early" else "$name $refusal" }
        private val bridged = ready(registration(app), portals = BridgedPortals(context, engine, web, storage = null))
        private val opened = host { openHere(bridged).also { if (hiddenAtOnce) bridged.notifyLifecycle(LifecycleState.PAUSED) } }
        val page get() = opened.page
        val runtime get() = runtimeOf(bridged)

        /** Its page writes down what it hears of being hidden and shown, for whoever asks later. */
        fun listen() = page.run(
            """
            const client = await window.moonpool.connect();
            client.onNotification(({ params }) => localStorage.setItem('$name', (localStorage.getItem('$name') ?? '') + params.state + ' '));
            return client.initialize();
            """,
        )

        fun start() = apply { page.awaitDocument() }

        /** What the host app does around a call of the library is one task of the UI thread, and here it is several calls. */
        fun set(vararg states: LifecycleState) = host { states.forEach(bridged::notifyLifecycle) }

        fun hide() = set(LifecycleState.PAUSED)

        fun show() = set(LifecycleState.RESUMED)

        fun close() = opened.close()

        fun state(): JSONObject = harness.onUi {
            val portal = bridged.portal!!
            JSONObject().put("active", portal.isActive).put("retiredBy", portal.retiredBy?.name ?: JSONObject.NULL)
                .put("attached", opened.webView.parent != null).put("destroyed", opened.webView.destroyed)
                .put("runtime", bridged.observations().phase.name)
                .put("documents", bridged.observations().channel[GuestChannel.Outcome.ADMITTED] ?: 0)
        }

        /** A Portal that is open also has a page that can use its host. */
        fun alive(): JSONObject = state().put("ping", page.run("return (await window.moonpool.connect()).call('portal.ping')"))
    }

    private fun opened(name: String, app: String = A) = Kept(name, app).start().also { it.listen() }

    /** Waits for [count] ends in all, and a little longer to see that it is not more. */
    private fun ends(count: Int): JSONArray {
        poll("$count ends") { harness.onUi { true.takeIf { ends.size >= count } } }
        settle()
        return harness.onUi { JSONArray(ends) }
    }

    private fun limit(number: Int) = host { OpenPortals.limit = number }

    /** Closes what is left, so that the next scenario begins with nothing. */
    private fun finish(vararg portals: Kept) {
        portals.forEach { it.close() }
        harness.onUi {
            ends.clear()
            OpenPortals.limit = 3
        }
    }

    /** E02: which one ends, in the order of hiding and not of opening, whichever mini app it has. */
    fun order(): JSONObject {
        val result = JSONObject().put("limit", harness.onUi { OpenPortals.limit })
        val one = opened("one")
        val two = opened("two", B)
        one.hide()
        val three = opened("three")
        two.hide()
        one.show()
        three.hide()
        // Two has been hidden longest, and hiding it again changes nothing. Then comes three.
        two.hide()
        result.put("three", ends(0))
        val four = opened("four", B)
        result.put("fourth", ends(1))
        one.hide()
        val five = opened("five")
        result.put("fifth", ends(2))
        five.close()
        val six = opened("six", B)
        result.put("after one is closed", ends(2))
        result.put("ended", JSONArray(listOf(two, three, five).map { it.state() }))
            .put("open", JSONArray(listOf(one, four, six).map { it.alive() }))
        finish(one, four, six)
        return result
    }

    /** E03: a screen with five of them, of which the host hides one after the other. */
    fun visible(): JSONObject {
        val result = JSONObject()
        val (one, two, three, four, five) = listOf("one", "two", "three", "four", "five").map { opened(it, if (it == "two") B else A) }
        result.put("five", ends(0))
        two.hide()
        result.put("one hidden", ends(1))
        four.hide()
        result.put("two hidden", ends(2))
        five.hide()
        result.put("three hidden", ends(2))
        result.put("ended", JSONArray(listOf(two, four).map { it.state() })).put("open", JSONArray(listOf(one, three, five).map { it.alive() }))
        finish(one, three, five)
        return result
    }

    /** E04: what the documents of hidden Portals hear before their end. */
    fun told(): JSONObject {
        val result = JSONObject()
        limit(9)
        val front = Kept("front").start()
        front.page.read("(localStorage.clear(), null)")
        front.listen()
        val hidden = opened("hidden").also { it.hide() }
        val late = Kept("late").start().also { it.hide() }
        late.listen()
        val silent = Kept("silent").start().also { it.hide() }
        val twice = opened("twice").also { it.set(LifecycleState.PAUSED, LifecycleState.RESUMED, LifecycleState.PAUSED) }
        result.put("room for nine", ends(0))
        limit(1)
        result.put("room for one", ends(4))
        val atOnce = opened("at once").also { it.hide() }
        result.put("no room", ends(5))
        // Its first document has not begun yet.
        val early = Kept("early", hiddenAtOnce = true)
        result.put("before the document", ends(6))
        result.put("heard", front.page.read("localStorage") ?: JSONObject.NULL)
            .put("ended", JSONArray(listOf(hidden, late, silent, twice, atOnce, early).map { it.state() }))
            .put("open", front.alive())
        finish(front)
        return result
    }

    /** E05: one that is shown again before its end, and one whose runtime does not get to telling its document. */
    fun between(): JSONObject {
        val result = JSONObject()
        limit(1)
        val front = Kept("front").start()
        front.page.read("(localStorage.clear(), null)")
        val back = opened("back").also { it.set(LifecycleState.PAUSED, LifecycleState.RESUMED) }
        // After a second a Portal ends whether its document knows or not.
        Thread.sleep(1_000)
        result.put("shown again", ends(0)).put("back", back.alive()).put("heard", front.page.read("localStorage") ?: JSONObject.NULL)
        val busy = opened("busy")
        val isolate = PortalHostRuntime::class.java.getDeclaredField("isolate").apply { isAccessible = true }.get(busy.runtime)!!
        isolate.javaClass.getMethod("evaluateJavaScriptAsync", String::class.java)
            .invoke(isolate, "const end = Date.now() + 20000; while (Date.now() < end) {} ''")
        busy.hide()
        val start = System.nanoTime()
        poll("the end") { harness.onUi { true.takeIf { ends.isNotEmpty() } } }
        result.put("milliseconds", TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - start))
            .put("busy", ends(1)).put("ended", busy.state())
        finish(front, back)
        return result
    }

    /** E06: the number that the host chooses. */
    fun number(): JSONObject {
        fun tried(step: () -> Unit) = runCatching(step).exceptionOrNull().let { (it?.cause ?: it)?.javaClass?.simpleName ?: "done" }
        val result = JSONObject().put("zero", tried { limit(0) }).put("another thread", tried { OpenPortals.limit = 2 })
            .put("afterwards", harness.onUi { OpenPortals.limit })
        limit(5)
        val portals = listOf("one", "two", "three", "four", "five").map { name -> opened(name).also { it.hide() } }
        result.put("five hidden", ends(0))
        limit(2)
        result.put("room for two", ends(3)).put("open", JSONArray(portals.drop(3).map { it.alive() }))
        finish(*portals.toTypedArray())
        return result
    }

    /** E07: each warning of the system, in front and in the background. */
    fun warnings(): JSONObject {
        val levels = ArrayList<Int>()
        val listener = object : ComponentCallbacks2 {
            override fun onTrimMemory(level: Int) {
                levels += level
            }

            override fun onConfigurationChanged(newConfig: Configuration) = Unit

            @Deprecated("Android calls onTrimMemory too")
            override fun onLowMemory() = Unit
        }
        harness.onUi { context.applicationContext.registerComponentCallbacks(listener) }
        val result = JSONObject()
        fun warn(level: String, count: Int) {
            val before = harness.onUi { levels.size }
            harness.ask("trim $level")
            poll("the warning $level") { harness.onUi { true.takeIf { levels.size > before } } }
            result.put(level, ends(count))
        }
        val front = opened("front")
        val one = opened("one").also { it.hide() }
        val two = opened("two", B).also { it.hide() }
        warn("RUNNING_MODERATE", 0)
        warn("RUNNING_LOW", 2)
        val three = opened("three", B).also { it.hide() }
        val four = opened("four").also { it.hide() }
        warn("RUNNING_CRITICAL", 4)
        result.put("in front", front.alive())

        val five = opened("five").also { it.hide() }
        val six = opened("six", B).also { it.hide() }
        // The host hides what was visible when the user leaves.
        harness.leave()
        front.hide()
        result.put("left", ends(4))
        warn("BACKGROUND", 4)
        warn("MODERATE", 6)
        val seven = opened("seven", B).also { it.hide() }
        warn("COMPLETE", 7)
        harness.comeBack()
        seven.show()
        result.put("seven", seven.alive()).put("levels", harness.onUi { JSONArray(levels) })
            .put("ended", JSONArray(listOf(one, two, three, four, five, six, front).map { it.state() }))
        harness.onUi { context.applicationContext.unregisterComponentCallbacks(listener) }
        finish(seven)
        return result
    }

    /** E08: how soon the system would end the process of the one page that is open. */
    fun standing(): JSONObject {
        val portal = opened("one")
        harness.ask("scores shown")
        portal.hide()
        harness.ask("scores hidden")
        portal.show()
        harness.ask("scores again")
        return JSONObject().put("open", portal.alive()).also { finish(portal) }
    }

    /** E09: the empty view that a host can ask for, before this process has opened any Portal. */
    fun warmUp(): JSONObject {
        harness.onUi { repeat(3) { PortalWeb.warmUp(context) } }
        settle()
        harness.ask("scores warm")
        val portal = opened("one")
        return JSONObject().put("open", portal.alive()).put("ends", ends(0)).also { finish(portal) }
    }

    private companion object {
        const val A = "com.example.provider.a"
        const val B = "com.example.bridge.b"
    }
}
