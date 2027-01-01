package org.moonpool.android.host

/**
 * SPEC §4.8.1: what the host holds for one Portal at a time besides the calls that run. These are guest texts that the
 * kernel has not read, calls that wait, each with the length of its guest text, and answers of the kernel itself that
 * have not left the host. A page can make as many as it likes, so there is a limit. Any thread.
 */
internal class HeldTexts {
    private var texts = 0
    private var units = 0L

    /** How often everything was dropped. What was taken before counts no more. */
    private var drops = 0

    /** The room for one text of [length] units. */
    inner class Room internal constructor(length: Int) {
        var length = length
            private set
        private val since = drops
        private var open = true

        /** An answer of [length] units takes the place of the text. It may be longer than the limit allows a text to be. */
        fun keep(length: Int) = change {
            units += length - this.length
            this.length = length
        }

        fun free() = change {
            texts -= 1
            units -= length
            open = false
        }

        private fun change(action: () -> Unit) = synchronized(this@HeldTexts) { if (open && since == drops) action() }
    }

    /** Null if there is no room for a guest text of [length] units: it has to be dropped. */
    @Synchronized
    fun take(length: Int): Room? = if (texts >= MAX_TEXTS || units + length > MAX_UNITS) null else add(length)

    /** Room for an answer of the kernel for which no guest text has any. */
    @Synchronized
    fun add(length: Int): Room {
        texts += 1
        units += length
        return Room(length)
    }

    /** The document has ended, and everything that was held for it has been dropped. */
    @Synchronized
    fun clear() {
        drops += 1
        texts = 0
        units = 0
    }

    private companion object {
        /** Exactly what the client lets a page have unanswered, so that no client of the library loses a text. */
        const val MAX_TEXTS = 1_100
        const val MAX_UNITS = 9_437_184L
    }
}
