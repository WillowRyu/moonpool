package org.moonpool.android.guest

import java.util.concurrent.atomic.AtomicInteger

/**
 * SPEC §4.8.1 limits what the host holds of a page. But WebView puts a text into the memory of the host app and into the
 * queue of its UI thread before the host can look at it. So a page has at most two batches of texts on their way, and the
 * host tells it when it has taken a whole one. This is the host's count for one document; guest-adapter.js has the page's,
 * which ends a batch with the same text.
 *
 * @param onTaken runs once for each batch, on the thread that takes the last of its texts
 */
internal class TextBatches(private val onTaken: () -> Unit) {
    private inner class Batch {
        var texts = 0
        var units = 0

        /** The texts of this batch that the host has not taken, and one more until it is complete. */
        private val missing = AtomicInteger(1)

        fun add(length: Int) {
            texts += 1
            units += length
            missing.incrementAndGet()
        }

        fun take() {
            if (missing.decrementAndGet() == 0) onTaken()
        }
    }

    private var batch = Batch()

    /** A text of [length] units has come. Run the result once, on any thread, when the host has taken the text. */
    fun add(length: Int): () -> Unit {
        val current = batch
        current.add(length)
        if (current.texts == MAX_TEXTS || current.units >= MAX_UNITS) {
            batch = Batch()
            current.take()
        }
        return current::take
    }

    private companion object {
        // Agreed with guest-adapter.js.
        const val MAX_TEXTS = 64
        const val MAX_UNITS = 1_048_576
    }
}
