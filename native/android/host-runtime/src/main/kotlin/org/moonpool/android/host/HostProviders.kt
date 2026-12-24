package org.moonpool.android.host

import java.util.concurrent.CompletionStage
import org.json.JSONObject

/**
 * SPEC §6.3: the public profile of whoever uses the host app. The mini app reads
 * all of it, so it never holds a credential (§9.4).
 */
class Profile(val displayName: String, val avatarUrl: String? = null)

/**
 * SPEC §6.3 `profile.*`, implemented by the host app.
 *
 * This holds for every provider. The shared kernel has checked the grant and the
 * parameters before a call gets here (§9.3, §9.6). A call comes on the Portal
 * runtime's own thread, and the document that asked cannot be replaced or closed
 * until it returns. So it starts its work, returns at once and never waits for
 * another thread. The stage may complete later and on any thread. Whatever fails,
 * the mini app learns only that the call failed.
 */
fun interface ProfileProvider {
    fun get(): CompletionStage<Profile>
}

/**
 * SPEC §6.3 `storage.*`, implemented by the host app. Partition the data by
 * `miniAppId`, which comes from the trusted registration and never from the mini
 * app. Portals of one app share their data. A value is the JSON text of what the
 * mini app stored: keep it unchanged and answer the same text.
 */
interface StorageProvider {
    /** Completes with the value of [key], or with null only if there is none. */
    fun get(miniAppId: String, key: String): CompletionStage<String?>

    /** Completes once the write is done. */
    fun set(miniAppId: String, key: String, value: String): CompletionStage<*>

    /** Completes once [key] is gone, also if it was never there. */
    fun delete(miniAppId: String, key: String): CompletionStage<*>
}

/**
 * The capabilities this host has. The kernel answers `-32001` for the others
 * (SPEC §4.4). Having one here grants nothing: only the granted scopes do (§9.7).
 */
class HostProviders(val profile: ProfileProvider? = null, val storage: StorageProvider? = null) {
    /** As `createNativeProviders` of the shared bundle knows them. */
    internal val names: List<String>
        get() = listOfNotNull("profile".takeIf { profile != null }, "storage".takeIf { storage != null })

    /**
     * Starts the provider's method for one call of the kernel, which has decided
     * everything else. The stage has the answer's text.
     */
    internal fun start(miniAppId: String, method: String, arguments: List<String>): CompletionStage<String> =
        when (method) {
            "profile.get" -> checkNotNull(profile).get().thenApply { it.toJson() }
            // A key without a value answers null, which no mini app can store (§6.3).
            "storage.get" -> checkNotNull(storage).get(miniAppId, arguments[0]).thenApply { it ?: "null" }
            "storage.set" -> checkNotNull(storage).set(miniAppId, arguments[0], arguments[1]).thenApply { "" }
            "storage.delete" -> checkNotNull(storage).delete(miniAppId, arguments[0]).thenApply { "" }
            else -> throw IllegalArgumentException("unknown provider call")
        }

    // `put` leaves out a member whose value is null.
    private fun Profile.toJson() = JSONObject().put("displayName", displayName).put("avatarUrl", avatarUrl).toString()
}
