package org.moonpool.android.host

import android.os.SharedMemory
import android.system.ErrnoException
import java.nio.ByteOrder
import java.nio.CharBuffer

/**
 * Where long texts lie while they wait. Android limits the Java heap of every app, and an app that needs more ends. A mini
 * app can make its host keep many long texts (SPEC §4.8.1). So these lie in memory outside of the heap, which nobody else
 * gets to know. The system has it back once nothing refers to the text any more.
 */
object LongTexts {
    /** Room for a text of at most [units] units. It is in the heap if it is small. */
    fun room(units: Int): CharBuffer = if (units < LONG) CharBuffer.allocate(units) else outside(units)

    /** Room outside of the heap, or inside if there is no other memory. */
    private fun outside(units: Int): CharBuffer {
        val memory = try {
            // What is mapped stays when the descriptor is closed.
            SharedMemory.create(null, units * Char.SIZE_BYTES).use(SharedMemory::mapReadWrite)
        } catch (_: ErrnoException) {
            return CharBuffer.allocate(units)
        }
        return memory.order(ByteOrder.nativeOrder()).asCharBuffer()
    }

    /** [text] itself, or a copy of it outside of the heap if it is a string with [from] units or more. */
    internal fun of(text: CharSequence, from: Int = LONG): CharSequence {
        if (text !is String || text.length < from) return text
        val room = outside(text.length)
        add(text, room)
        room.flip()
        return room
    }

    /** Puts all of [text] into [room], behind what is there. */
    internal fun add(text: String, room: CharBuffer) {
        // Many units at once. One by one they would take several times as long.
        val piece = CharArray(minOf(LONG, text.length))
        for (start in text.indices step LONG) {
            val end = minOf(start + LONG, text.length)
            text.toCharArray(piece, 0, start, end)
            room.put(piece, 0, end - start)
        }
    }

    /** From so many units on a text is a long one. */
    internal const val LONG = 16 * 1024
}
