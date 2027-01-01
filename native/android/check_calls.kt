package org.moonpool.android.host

import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Writes calls of the adapter for check_calls.py: each script, and before it the code units of its arguments. */
fun main(arguments: Array<String>) {
    val everyUnit = (0..0xFFFF).map { it.toChar().toString() }
    val special = "a\"\\\n\r\u0000\u007F\u00E9\u2028\uAC00\uD83D\uDE00\uFEFF\uFFFF".map(Char::toString)
    val calls = everyUnit.map { listOf(it) } +
        special.flatMap { first -> special.flatMap { second -> special.map { third -> listOf(first + second + third) } } } +
        listOf(emptyList(), listOf(""), listOf("1", "", "\uAC00", "\"")) +
        // The page's letters may not cost more on their way than they have to.
        listOf("a", "\uAC00", "\u00E9", "\uD83D\uDE00").map { listOf(it.repeat(LETTERS)) } +
        // The pieces of a script end anywhere in a letter.
        (0..3).flatMap { shift -> listOf("\uAC00", "\u00E9", "\uD83D\uDE00", "\"", "\n").map { listOf("a".repeat(shift) + it.repeat(LETTERS)) } }
    File(arguments.single()).bufferedWriter().use { file ->
        for (texts in calls) {
            file.write(texts.joinToString(",") { text -> text.map { "%04x".format(it.code) }.joinToString("") } + "\n")
            // A script has no line break: check_calls.mjs reads the file by lines.
            val script = script(AdapterCall("echo", *texts.toTypedArray()))
            file.write("${texts.size} $script\n")
            check(script == script(AdapterCall("echo", *texts.map(::outside).toTypedArray()))) { "another script from outside of the heap" }
        }
    }
}

/** What LongTexts makes of a long text, with other memory around it. */
private fun outside(text: String): CharSequence {
    val room = ByteBuffer.allocateDirect((text.length + 2) * Char.SIZE_BYTES).order(ByteOrder.nativeOrder()).asCharBuffer()
    return room.put("x$text").put('"').flip().position(1).limit(1 + text.length)
}

private fun script(call: AdapterCall): String {
    val octets = ByteArrayOutputStream().also(call::writeTo).toByteArray()
    check(octets.size.toLong() == call.length) { "${octets.size} octets instead of ${call.length}" }
    return octets.decodeToString(throwOnInvalidSequence = true)
}

private const val LETTERS = 20_000
