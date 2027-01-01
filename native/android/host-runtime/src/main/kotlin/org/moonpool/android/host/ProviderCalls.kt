package org.moonpool.android.host

/**
 * SPEC §4.8.1: which provider calls of one Portal run, over all of its documents, and which wait for a place. At most
 * six run at a time, and six of `http.request` besides them. Short calls can ask for long answers, so this is what
 * limits the memory that a page can take with them.
 *
 * It only keeps the order and the places. Whoever uses it starts the providers, and keeps other threads out.
 */
internal class ProviderCalls<C : ProviderCalls.Call> {
    /** @param units the length of the guest text that asks for the call */
    abstract class Call(val units: Int, val isRequest: Boolean) {
        internal var providerHasEnded = false
        internal var responseIsGone = false
    }

    private class Group {
        private var calls = 0
        private var units = 0

        fun hasPlace(call: Call) = calls < MAX_CALLS && units + call.units <= MAX_UNITS

        fun add(call: Call) {
            calls += 1
            units += call.units
        }

        fun remove(call: Call) {
            calls -= 1
            units -= call.units
        }
    }

    private val requests = Group()
    private val others = Group()

    /** In the order of their arrival. */
    private val waiting = LinkedHashSet<C>()
    private val running = HashSet<C>()

    private fun groupOf(call: Call) = if (call.isRequest) requests else others

    /** [call] waits from now on. */
    fun add(call: C) {
        waiting += call
    }

    /** The next call that has to start now, if there is one. It has its place from here on. */
    fun next(): C? {
        // Only a request that waits holds up nobody. Otherwise an upload would stop the storage.
        val call = waiting.firstOrNull { groupOf(it).hasPlace(it) || !it.isRequest }
        if (call == null || !groupOf(call).hasPlace(call)) return null
        waiting -= call
        running += call
        groupOf(call).add(call)
        return call
    }

    /** Nothing that the provider has begun for [call] goes on. */
    fun providerEnded(call: C) {
        call.providerHasEnded = true
        giveBack(call)
    }

    /** The response to [call] has left the host, or nobody will get one. */
    fun responseGone(call: C) {
        call.responseIsGone = true
        giveBack(call)
    }

    private fun giveBack(call: C) {
        if (call.providerHasEnded && call.responseIsGone && running.remove(call)) groupOf(call).remove(call)
    }

    /** [call] will not start any more. Returns false if it does not wait. */
    fun withdraw(call: C) = waiting.remove(call)

    /** Returns the calls that waited, which nobody starts any more. Those that run keep their places until their provider has ended. */
    fun endDocument(): List<C> {
        running.toList().forEach(::responseGone)
        return waiting.toList().also { waiting.clear() }
    }

    private companion object {
        const val MAX_CALLS = 6
        /** As much as the longest text. SPEC allows twice that, but what runs is in the Java heap of the host app. */
        const val MAX_UNITS = 4_194_304
    }
}
