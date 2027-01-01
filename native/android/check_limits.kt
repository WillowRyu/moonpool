package org.moonpool.android.host

import java.util.Random
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread
import kotlin.system.exitProcess
import org.moonpool.android.guest.TextBatches

/** For check_limits.py: SPEC §4.8.1 for one Portal, first rule by rule and then at random next to a slow model. */
private const val LONGEST = 4_194_304
private val failures = ArrayList<String>()
private var checks = 0

private fun expect(expected: Any?, actual: Any?, what: String) {
    checks += 1
    if (expected != actual) failures += "$what: expected $expected, got $actual"
}

private class Named(val name: String, units: Int, isRequest: Boolean) : ProviderCalls.Call(units, isRequest) {
    override fun toString() = name
}

private fun call(name: String, units: Int = 100) = Named(name, units, isRequest = name.startsWith("http"))

/** Adds these calls, and then gives places to as many as can have one. */
private fun ProviderCalls<Named>.arrive(vararg calls: Named): List<Named> {
    calls.forEach(::add)
    return started()
}

private fun ProviderCalls<Named>.started() = generateSequence(::next).toList()

private fun ProviderCalls<Named>.finish(call: Named) {
    providerEnded(call)
    responseGone(call)
}

private val rules = linkedMapOf<String, () -> Unit>(
    "a batch ends with the text by which it has 64 texts or 1,048,576 units" to {
        var taken = 0
        val batches = TextBatches { taken += 1 }
        // guest-adapter.test.mjs sends texts of the same lengths, and the page's batches have to end with the same ones.
        val lengths = listOf(1_048_575, 1, LONGEST, 5, 1_048_576, 1_048_576, 7)
        expect(listOf(0, 1, 2, 2, 3, 4, 4), lengths.map { batches.add(it)().let { taken } }, "batches after each text")
        repeat(62) { batches.add(1)() }
        expect(4, taken, "after 63 short texts")
        batches.add(1)()
        expect(5, taken, "after 64")
    },
    "a batch is taken with the last of its texts, whichever that is" to {
        var taken = 0
        val batches = TextBatches { taken += 1 }
        val texts = List(3 * 64) { batches.add(1) }
        texts.subList(64, 128).reversed().forEach { it() }
        expect(1, taken, "the second batch before the first")
        texts.subList(1, 64).forEach { it() }
        expect(1, taken, "the first without its first text")
        texts.first()()
        expect(2, taken, "with it")
    },
    "a batch is taken once, also if several threads take its texts" to {
        val taken = AtomicInteger()
        val batches = TextBatches { taken.incrementAndGet() }
        val texts = List(1_000 * 64) { batches.add(1) }
        List(8) { of -> thread { for (index in of until texts.size step 8) texts[index]() } }.forEach(Thread::join)
        expect(1_000, taken.get(), "batches")
    },
    "six calls run at a time, and six http.request besides them" to {
        val calls = ProviderCalls<Named>()
        val others = List(7) { call("get$it") }
        val requests = List(7) { call("http$it") }
        expect(others.take(6) + requests.take(6), calls.arrive(*(others.take(6) + requests.take(6)).toTypedArray()), "the first twelve")
        expect(emptyList<Named>(), calls.arrive(requests[6], others[6]), "the thirteenth and the fourteenth")
        calls.finish(others[2])
        expect(listOf(others[6]), calls.started(), "after another call")
        calls.finish(requests[5])
        expect(listOf(requests[6]), calls.started(), "after a request")
    },
    "a call that waits holds up every later one, and a request that waits nobody" to {
        val calls = ProviderCalls<Named>()
        val requests = List(6) { call("http$it") }
        calls.arrive(*requests.toTypedArray())
        expect("[get0]", "${calls.arrive(call("http6"), call("get0"))}", "a request waits")
        val others = List(5) { call("get${it + 1}") }
        calls.arrive(*others.toTypedArray())
        calls.finish(requests[0])
        expect("[http6]", "${calls.started()}", "the request that came first")
        calls.finish(requests[1])
        expect("[]", "${calls.arrive(call("get6"), call("http7"), call("get7"))}", "a request with a free place behind a call without one")
        calls.finish(others[0])
        expect("[get6, http7]", "${calls.started()}", "both in their order")
    },
    "the guest texts of a group have 8,388,608 units together" to {
        for (kind in listOf("get", "http")) {
            val calls = ProviderCalls<Named>()
            val first = call("${kind}0", LONGEST)
            val second = call("${kind}1", LONGEST - 1)
            expect("[${kind}0, ${kind}1, ${kind}2]", "${calls.arrive(first, second, call("${kind}2", 1), call("${kind}3", 1))}", "$kind, exactly")
            calls.finish(second)
            expect("[${kind}3, ${kind}4]", "${calls.arrive(call("${kind}4", LONGEST - 2), call("${kind}5", 1))}", "$kind, exactly again")
        }
    },
    "a short request passes a long one that waits" to {
        val calls = ProviderCalls<Named>()
        val long = List(3) { call("http$it", 3_000_000) }
        expect("[http0, http1, http3]", "${calls.arrive(*long.toTypedArray(), call("http3"))}", "started")
        calls.finish(long[0])
        expect("[http2]", "${calls.started()}", "the long one")
    },
    "a call keeps its place until its provider has ended and its response is gone" to {
        for (endsFirst in listOf(true, false)) {
            val calls = ProviderCalls<Named>()
            val running = List(6) { call("get$it") }
            calls.arrive(*running.toTypedArray(), call("get6"))
            if (endsFirst) calls.providerEnded(running[0]) else calls.responseGone(running[0])
            expect("[]", "${calls.started()}", "after the one")
            if (endsFirst) calls.responseGone(running[0]) else calls.providerEnded(running[0])
            expect("[get6]", "${calls.started()}", "after both")
            calls.finish(running[0])
            calls.add(call("get7"))
            expect("[]", "${calls.started()}", "a place is given back once")
        }
    },
    "a call that is withdrawn never starts" to {
        val calls = ProviderCalls<Named>()
        val requests = List(8) { call("http$it") }
        calls.arrive(*requests.toTypedArray())
        expect(true, calls.withdraw(requests[6]), "one that waits")
        expect(false, calls.withdraw(requests[6]), "the same again")
        expect(false, calls.withdraw(requests[0]), "one that runs")
        calls.finish(requests[0])
        expect("[http7]", "${calls.started()}", "the next")
    },
    "a new document finds no calls that wait, and the places that are still taken" to {
        val calls = ProviderCalls<Named>()
        val old = List(8) { call("old$it") }
        calls.arrive(*old.toTypedArray())
        calls.providerEnded(old[0])
        calls.responseGone(old[1])
        expect(old.drop(6), calls.endDocument(), "dropped")
        // Nobody waits for the response of the first any more. The providers of the others go on.
        val new = List(3) { call("new$it") }
        expect("[new0]", "${calls.arrive(*new.toTypedArray())}", "at once")
        calls.providerEnded(old[1])
        expect("[new1]", "${calls.started()}", "after the provider of an old call")
        calls.providerEnded(old[5])
        expect("[new2]", "${calls.started()}", "after another")
        expect(emptyList<Named>(), calls.endDocument(), "nothing waits")
    },
    "the host holds 1,100 texts and 9,437,184 units" to {
        val held = HeldTexts()
        val rooms = List(1_100) { checkNotNull(held.take(1)) }
        expect(null, held.take(0), "one text more")
        rooms[7].free()
        rooms[7].free()
        val long = checkNotNull(held.take(1))
        expect(null, held.take(1), "a room is given back once")
        rooms.forEach(HeldTexts.Room::free)
        long.free()
        val two = List(2) { checkNotNull(held.take(LONGEST)) }
        expect(null, held.take(9_437_184 - 2 * LONGEST + 1), "one unit more")
        val rest = checkNotNull(held.take(9_437_184 - 2 * LONGEST))
        expect(null, held.take(1), "nothing is left")
        two[0].free()
        expect(true, held.take(LONGEST) != null, "the room of the first")
        rest.free()
    },
    "an answer takes the room of its text, also if it is longer" to {
        val held = HeldTexts()
        val long = checkNotNull(held.take(LONGEST))
        val other = checkNotNull(held.take(LONGEST))
        val rest = checkNotNull(held.take(9_437_184 - 2 * LONGEST))
        rest.keep(9_437_184 - 2 * LONGEST + 300)
        expect(null, held.take(0), "a host beyond the limit")
        long.keep(100)
        expect(null, held.take(LONGEST - 100 - 300 + 1), "one unit more")
        expect(true, held.take(LONGEST - 100 - 300) != null, "the rest of the first")
        other.free()
        other.keep(5)
        expect(true, held.take(LONGEST) != null, "a room that was given back keeps nothing")
        val again = HeldTexts()
        checkNotNull(again.take(70)).apply { keep(90) }.free()
        expect(true, List(2) { again.take(LONGEST) }.all { it != null }, "nothing is left of an answer that has gone")
        expect(true, again.take(9_437_184 - 2 * LONGEST) != null && again.take(1) == null, "and not too much is given back")
    },
    "an answer without a text is held as well" to {
        val held = HeldTexts()
        val rooms = List(1_100) { checkNotNull(held.take(1)) }
        val late = held.add(10)
        rooms[0].free()
        expect(null, held.take(1), "1,100 are left")
        late.free()
        expect(true, held.take(1) != null, "after the answer")
    },
    "nothing of a document that has ended counts" to {
        val held = HeldTexts()
        val old = List(1_100) { checkNotNull(held.take(8_000)) }
        held.clear()
        val new = List(1_100) { checkNotNull(held.take(8_000)) }
        old.forEach(HeldTexts.Room::free)
        old.forEach { it.keep(0) }
        expect(null, held.take(0), "what the old texts give back")
        expect(1_100, new.size, "the new ones")
    },
)

/** What SPEC says, written down as directly as possible. */
private class Model {
    val waiting = ArrayList<Named>()
    val running = ArrayList<Named>()
    val ended = HashSet<Named>()
    val gone = HashSet<Named>()

    private fun hasPlace(call: Named): Boolean {
        val group = running.filter { it.isRequest == call.isRequest }
        return group.size < 6 && group.sumOf { it.units.toLong() } + call.units <= 8_388_608
    }

    fun next(): Named? {
        val call = waiting.firstOrNull { call ->
            val before = waiting.subList(0, waiting.indexOf(call))
            hasPlace(call) && before.all { it.isRequest && !hasPlace(it) }
        } ?: return null
        waiting -= call
        running += call
        return call
    }

    fun settle() = running.removeAll { it in ended && it in gone }
}

private fun compareAtRandom(seed: Long) {
    val random = Random(seed)
    val calls = ProviderCalls<Named>()
    val model = Model()
    var made = 0
    repeat(400) { step ->
        val at = "seed $seed, step $step"
        when (random.nextInt(10)) {
            in 0..4 -> {
                made += 1
                val units = if (random.nextInt(3) == 0) random.nextInt(LONGEST + 1) else random.nextInt(1_000)
                val call = call(if (random.nextBoolean()) "http$made" else "get$made", units)
                calls.add(call)
                model.waiting += call
            }
            in 5..6 -> model.running.filter { it !in model.ended }.randomOrNull(random)?.let {
                calls.providerEnded(it)
                model.ended += it
            }
            in 7..8 -> model.running.filter { it !in model.gone }.randomOrNull(random)?.let {
                calls.responseGone(it)
                model.gone += it
            }
            else -> if (random.nextInt(8) == 0) {
                expect(model.waiting.toList(), calls.endDocument(), "$at, the end of the document")
                model.waiting.clear()
                model.gone += model.running
            } else {
                (model.waiting + model.running).randomOrNull(random)?.let { expect(model.waiting.remove(it), calls.withdraw(it), "$at, withdrawn") }
            }
        }
        model.settle()
        expect(generateSequence(model::next).toList(), calls.started(), at)
    }
}

private fun <T> List<T>.randomOrNull(random: Random) = if (isEmpty()) null else this[random.nextInt(size)]

fun main() {
    for ((name, rule) in rules) {
        val before = failures.size
        try {
            rule()
        } catch (failure: RuntimeException) {
            failures += "$name: $failure"
        }
        if (failures.size > before) println("FAILED $name")
    }
    for (seed in 1L..3_000L) compareAtRandom(seed)
    failures.take(20).forEach(::println)
    println(if (failures.isEmpty()) "$checks checks: the host keeps to the limits" else "${failures.size} of $checks checks failed")
    if (failures.isNotEmpty()) exitProcess(1)
}
