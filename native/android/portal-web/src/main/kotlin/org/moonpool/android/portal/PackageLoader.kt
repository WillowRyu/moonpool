package org.moonpool.android.portal

import android.content.res.AssetManager
import android.net.Uri
import android.webkit.WebResourceResponse
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction
import java.util.Locale

/**
 * One local answer from [PackageLoader]. [body] streams the file or remote image
 * and is empty for `HEAD` and every failure. A remote image's body can still
 * fail with a [RemoteImageException] while it is read. Whoever receives the
 * response closes it.
 *
 * @property imageFailure why a remote image was answered with 502, for the
 *   host's own diagnosis; the mini app does not see it.
 */
class LoaderResponse internal constructor(
    val status: Int,
    val mimeType: String,
    val headers: Map<String, String>,
    val body: InputStream,
    val imageFailure: RemoteImageException.Reason? = null,
) {
    val reasonPhrase: String get() = REASONS.getValue(status)

    fun toWebResourceResponse(): WebResourceResponse = toWebResourceResponse(emptyMap())

    internal fun toWebResourceResponse(more: Map<String, String>): WebResourceResponse {
        val encoding = if (mimeType in TEXT_TYPES) "utf-8" else null
        return WebResourceResponse(mimeType, encoding, status, reasonPhrase, headers + more, body)
    }

    private companion object {
        val REASONS = mapOf(
            200 to "OK",
            400 to "Bad Request",
            403 to "Forbidden",
            404 to "Not Found",
            405 to "Method Not Allowed",
            414 to "URI Too Long",
            415 to "Unsupported Media Type",
            502 to "Bad Gateway",
        )
        val TEXT_TYPES = setOf("text/html", "text/css", "text/javascript", "text/plain", "application/json", "image/svg+xml")
    }
}

/**
 * SPEC §8.3: serves one registered app's package from APK assets at its exact
 * origin, and fails every other request for a Moonpool origin locally.
 *
 * The package root is a fixed asset directory chosen by trusted registration.
 * A request selects only a path under it: each path segment is decoded once as
 * strict UTF-8, decoded separators and controls are refused, and dot segments
 * may not climb above the root. APK assets have no symbolic links, so the file
 * opened is the file the path names.
 *
 * SPEC §8.5: a registered remote image answers only its own exact path, which
 * must not be in the package.
 */
class PackageLoader(
    private val assets: AssetManager,
    val identity: MiniAppIdentity,
    packageRoot: String,
    imageRegistration: RemoteImageRegistration = RemoteImageRegistration(),
) {
    /** An image path is also a file or directory of the package. */
    internal class ImageConflictException(path: String) : IllegalArgumentException("image path is in the package: $path")

    private val root: String = packageRoot.also { require(isValidRoot(it)) { "invalid package root" } }

    private val images: RemoteImages =
        requireNotNull(RemoteImages.of(imageRegistration)) { "invalid image registration" }

    init {
        images.paths.firstOrNull { inPackage("$root/$it") }?.let { throw ImageConflictException(it) }
    }

    /**
     * Where WebView reports a frame, embedded page or form that [policy] stopped because it
     * leads out of the app (SPEC §9.2). A Portal ends when a report arrives. A page
     * that posts here itself only ends its own Portal.
     */
    internal val violationUrl = "${identity.origin}/.moonpool/navigation"

    /**
     * SPEC §8.4 and §8.6: the two enforcing policies sent with every local response.
     * A document must meet both. The first limits frames, embedded pages and form
     * targets to the app's exact origin and has breaches reported. The second refuses
     * every worker, every embedded page and connections to other origins, and
     * reports nothing: none of these would leave the app.
     */
    val policy: String = "frame-src ${identity.origin}; object-src ${identity.origin}; " +
        "form-action ${identity.origin}; report-uri $violationUrl, " +
        "worker-src 'none'; object-src 'none'; connect-src ${identity.origin}"

    private val headers = mapOf(
        "Content-Security-Policy" to policy,
        "X-Content-Type-Options" to "nosniff",
    )

    /**
     * Answers a request for any Moonpool origin locally, never by the network.
     * Returns null only for other hosts, which the request policy governs.
     * Blocks on the network for a remote image, so never call it on the UI thread.
     */
    fun respond(method: String, url: Uri): LoaderResponse? {
        val host = url.host?.lowercase(Locale.ROOT) ?: return null
        if (!isReserved(host)) return null
        if (!serves(url)) return failure(403)
        // Reading a path of millions of short segments takes seconds and tens of megabytes of the host app.
        if (url.encodedPath.orEmpty().length > MAX_PATH) return failure(414)
        images.route(url.encodedPath)?.let { route ->
            if (method != "GET") return failure(405)
            return try {
                LoaderResponse(200, route.type, headers, images.open(route))
            } catch (failed: RemoteImageException) {
                LoaderResponse(502, "text/plain", headers, empty(), failed.reason)
            }
        }
        if (method != "GET" && method != "HEAD") return failure(405)

        val path = when (val resolution = resolve(url.encodedPath)) {
            is Resolution.Refused -> return failure(resolution.status)
            is Resolution.File -> resolution.path
        }
        // A directory is never served: no listing and no index substitution.
        val listing = try {
            assets.list(path)
        } catch (unreadable: IOException) {
            return failure(404)
        }
        if (!listing.isNullOrEmpty()) return failure(404)
        val mimeType = MEDIA_TYPES[path.substringAfterLast('/').substringAfterLast('.', "").lowercase(Locale.ROOT)]
        // Opening the asset is the existence check; the stream is the body.
        val stream = try {
            assets.open(path, AssetManager.ACCESS_STREAMING)
        } catch (missing: IOException) {
            return failure(404)
        }
        if (mimeType == null || method == "HEAD") {
            stream.close()
            return if (mimeType == null) failure(415) else LoaderResponse(200, mimeType, headers, empty())
        }
        return LoaderResponse(200, mimeType, headers, stream)
    }

    /** Whether [url] is at the app's exact origin (SPEC §9.2). It may still name nothing. */
    internal fun serves(url: Uri): Boolean = url.scheme?.lowercase(Locale.ROOT) == "https" &&
        url.host?.lowercase(Locale.ROOT) == identity.host &&
        (url.port == -1 || url.port == 443) && url.encodedUserInfo == null

    /** Whether [path], relative to the package root and unencoded, is a registered remote image. */
    internal fun isRemoteImage(path: String): Boolean = path in images.paths

    /** Cancels this loader's image requests and refuses new ones. The package stays readable. */
    internal fun endImages() = images.end()

    private fun inPackage(path: String): Boolean = try {
        if (assets.list(path).isNullOrEmpty()) assets.open(path).close()
        true
    } catch (missing: IOException) {
        false
    }

    private sealed interface Resolution {
        class File(val path: String) : Resolution
        class Refused(val status: Int) : Resolution
    }

    private fun resolve(encodedPath: String?): Resolution {
        val raw = encodedPath.orEmpty().removePrefix("/").split('/')
        val decoded = raw.map { decodeSegment(it) ?: return Resolution.Refused(400) }
        val segments = ArrayList<String>()
        for (segment in decoded) {
            when (segment) {
                "", "." -> continue
                ".." -> if (segments.isEmpty()) return Resolution.Refused(403) else segments.removeAt(segments.lastIndex)
                else -> segments.add(segment)
            }
        }
        val last = decoded.last()
        if (segments.isEmpty() || last == "" || last == "." || last == "..") return Resolution.Refused(404)
        return Resolution.File(root + "/" + segments.joinToString("/"))
    }

    internal fun failure(status: Int) = LoaderResponse(status, "text/plain", headers, empty())

    companion object {
        /**
         * SPEC §8.4: the guarantee a store binding records at creation. The store
         * was emptied before its first guest, and every response this loader gives
         * carries `worker-src 'none'`, so a store that has only ever received its
         * documents holds no service worker. Change this name whenever that
         * guarantee changes. Rule 1 did not empty the store.
         */
        const val STORE_RULE = "worker-src-none/2"

        /** The length of an encoded path that is still looked up, as for the URL of a service request (ADR 0046). */
        private const val MAX_PATH = 8 * 1024

        /**
         * Whether [host], in lower case, can only name an app of Moonpool. A trailing dot
         * names the same DNS name, so it never escapes to the network either.
         */
        internal fun isReserved(host: String): Boolean = host.trimEnd('.').endsWith(".invalid")

        private fun empty(): InputStream = ByteArrayInputStream(ByteArray(0))

        /** A trusted package root: a relative asset directory with no empty, dot or control segment. */
        fun isValidRoot(root: String): Boolean = root.isNotEmpty() &&
            root.split('/').none { it == "" || it == "." || it == ".." } &&
            root.none { it == '\\' || PackageManifest.isControl(it) }

        /** A fixed table, so a file's media type does not depend on the device. */
        private val MEDIA_TYPES = mapOf(
            "html" to "text/html",
            "htm" to "text/html",
            "css" to "text/css",
            "js" to "text/javascript",
            "mjs" to "text/javascript",
            "json" to "application/json",
            "txt" to "text/plain",
            "svg" to "image/svg+xml",
            "png" to "image/png",
            "jpg" to "image/jpeg",
            "jpeg" to "image/jpeg",
            "gif" to "image/gif",
            "webp" to "image/webp",
            "ico" to "image/x-icon",
            "wasm" to "application/wasm",
            "woff" to "font/woff",
            "woff2" to "font/woff2",
        )

        /**
         * Decodes one encoded path segment exactly once. Returns null for a
         * malformed escape, bytes that are not strict UTF-8, a decoded `/` or
         * `\`, or a control character. A `%` produced by decoding is literal.
         */
        internal fun decodeSegment(segment: String): String? {
            val bytes = ByteArrayOutputStream()
            var index = 0
            while (index < segment.length) {
                if (segment[index] == '%') {
                    if (index + 2 > segment.lastIndex) return null
                    val high = hexValue(segment[index + 1])
                    val low = hexValue(segment[index + 2])
                    if (high < 0 || low < 0) return null
                    bytes.write(high * 16 + low)
                    index += 3
                } else {
                    val codePoint = segment.codePointAt(index)
                    if (codePoint in 0xd800..0xdfff) return null
                    bytes.write(String(Character.toChars(codePoint)).toByteArray(Charsets.UTF_8))
                    index += Character.charCount(codePoint)
                }
            }
            val text = try {
                Charsets.UTF_8.newDecoder()
                    .onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT)
                    .decode(ByteBuffer.wrap(bytes.toByteArray()))
                    .toString()
            } catch (invalid: CharacterCodingException) {
                return null
            }
            return text.takeIf { decoded -> decoded.none { it == '/' || it == '\\' || PackageManifest.isControl(it) } }
        }
    }
}
