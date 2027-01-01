package org.moonpool.android.http

import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.nio.channels.FileChannel
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.nio.file.StandardOpenOption
import org.json.JSONException
import org.json.JSONObject

/**
 * The cookies of one mini app that outlive the process: those with an expiry (ADR 0054). Every method returns once
 * the device has flushed what it did. It has no lock: its owner makes one call after the other.
 */
internal class SessionFile(private val directory: File, private val name: String) {
    private val file = File(directory, name)

    /** Not in place yet. A process can end before it is. */
    private val next = File(directory, "$name.next")

    /** Says that the session in [file] has ended, although the file could not be deleted. */
    private val ended = File(directory, "$name.ended")

    /** What an earlier process has left, in order of creation. Without a file there are none. */
    fun read(): List<Cookie> {
        if (ended.exists()) delete()
        Files.deleteIfExists(next.toPath())
        if (!Files.exists(file.toPath())) return emptyList()
        if (file.length() > MAX_OCTETS) throw IOException("the file is too long")
        return try {
            parse(JSONObject(file.readText()))
        } catch (invalid: JSONException) {
            throw IOException("not a file of cookies", invalid)
        } catch (invalid: IllegalArgumentException) {
            throw IOException("not a file of cookies", invalid)
        }
    }

    /**
     * Replaces the whole file at once. If that fails, the old one may still be there. A file that would be too long has
     * only the cookies that no script sees: a mini app must not take those off the device (SPEC §9.4).
     */
    fun write(cookies: List<Cookie>) {
        val octets = octets(cookies) ?: octets(cookies.filter { it.httpOnly }) ?: throw IOException("too many cookies")
        if (!directory.isDirectory) make()
        FileOutputStream(next).use {
            it.write(octets)
            it.fd.sync()
        }
        Files.move(next.toPath(), file.toPath(), StandardCopyOption.ATOMIC_MOVE)
        flush(directory)
    }

    fun delete() {
        if (!directory.isDirectory) return
        Files.deleteIfExists(next.toPath())
        Files.deleteIfExists(file.toPath())
        flush(directory)
        // Until here a later process has to know.
        if (Files.deleteIfExists(ended.toPath())) flush(directory)
    }

    /** For the next process, if [delete] has failed. */
    fun markEnded() {
        FileOutputStream(ended).use { it.fd.sync() }
        flush(directory)
    }

    private fun make() {
        if (!directory.mkdirs() && !directory.isDirectory) throw IOException("no directory for the cookies")
        // A directory is an entry of the one above it.
        generateSequence(directory.parentFile) { it.parentFile }.take(2).forEach(::flush)
    }

    /** Null as soon as it would be too long, because a jar can hold many times as much. */
    private fun octets(cookies: List<Cookie>): ByteArray? {
        val octets = ByteArrayOutputStream()
        octets.write("""{"version":$VERSION,"cookies":[""".toByteArray())
        val end = "]}".toByteArray()
        cookies.forEachIndexed { index, cookie ->
            if (index > 0) octets.write(','.code)
            octets.write(json(cookie).toString().toByteArray())
            if (octets.size() + end.size > MAX_OCTETS) return null
        }
        octets.write(end)
        return octets.toByteArray()
    }

    private fun json(cookie: Cookie) = cookie.run {
        JSONObject().put("name", identity.name).put("domain", identity.domain).put("path", identity.path)
            .put("hostOnly", identity.hostOnly).put("value", value).put("httpOnly", httpOnly)
            .put("secure", secure).put("sameSite", sameSite.name).put("expiresAt", expiresAt)
    }

    private fun parse(json: JSONObject): List<Cookie> {
        require(json.getInt("version") == VERSION) { "another version" }
        val cookies = json.getJSONArray("cookies")
        return List(cookies.length()) { index ->
            cookies.getJSONObject(index).run {
                val identity = CookieIdentity(getString("name"), getString("domain"), getString("path"), getBoolean("hostOnly"))
                Cookie(
                    identity, getString("value"), getBoolean("httpOnly"), getBoolean("secure"),
                    SameSite.valueOf(getString("sameSite")), getLong("expiresAt"),
                )
            }
        }
    }

    private companion object {
        const val VERSION = 1

        /** ADR 0054. Every change writes the whole file. */
        const val MAX_OCTETS = 1 shl 20

        /** Without this a loss of power could undo what has happened to the names in [directory]. */
        fun flush(directory: File) = FileChannel.open(directory.toPath(), StandardOpenOption.READ).use { it.force(true) }
    }
}
