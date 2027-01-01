package org.moonpool.android.host

import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionException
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
 *
 * Six calls of a Portal run at a time, and the others wait (SPEC §4.8.1). A stage that never completes takes up one of
 * these places until the Portal ends. So a provider that asks the user something needs an end of its own.
 *
 * Answer for the account that the Portal was prepared for, also if the host app has another one meanwhile.
 */
fun interface ProfileProvider {
    fun get(): CompletionStage<Profile>
}

/**
 * Whose stored values they are (SPEC §6.3): one mini app's, for one account of the host app. Both come from the
 * trusted host and never from the mini app. [account] is the key of the account, not its name.
 */
data class StoragePartition(val miniAppId: String, val account: String)

/**
 * SPEC §6.3 `storage.*`. [DeviceStorage] of this library implements it, and a host app may do it itself under the
 * same rules (ADR 0053).
 *
 * Portals of one app that are open for one account share their data, and nobody else gets it. A value is the JSON
 * text of what the mini app stored: keep it unchanged and answer the same text. Carry out the calls for one
 * partition in the order in which they come, also those whose document has ended.
 */
interface StorageProvider {
    /** Completes with the value of [key], or with null only if there is none. */
    fun get(partition: StoragePartition, key: String): CompletionStage<String?>

    /**
     * Completes once the change has been flushed to the device, so that it outlives this process. It happens as a
     * whole or not at all. If there is no room for it, the stage fails with a [StorageFullException] and the
     * old value stays.
     */
    fun set(partition: StoragePartition, key: String, value: String): CompletionStage<*>

    /** Completes once it has been flushed that [key] is gone, also if it was never there. Fails like [set]. */
    fun delete(partition: StoragePartition, key: String): CompletionStage<*>

    /**
     * No Portal of the app is there for this account any more. So whatever is open for the partition, such as a file, can be
     * closed after the calls that have come before. Others can come later, and then this comes again.
     */
    fun release(partition: StoragePartition) = Unit

    /**
     * Completes once everything that the mini app has stored is gone, for every account, and that has been flushed.
     * It must be possible to repeat it, because a process can end in the middle.
     */
    fun eraseApp(miniAppId: String): CompletionStage<*>

    /** The same for everything that any mini app has stored for [account], which is a [StoragePartition.account]. */
    fun eraseAccount(account: String): CompletionStage<*>
}

/** SPEC §6.3: no room for a change, in the limit of the app or on the device. The mini app hears of it. */
class StorageFullException(cause: Throwable? = null) : Exception("no room for this change", cause)

/**
 * The capabilities this host has. The kernel answers `-32001` for the others
 * (SPEC §4.4). Having one here grants nothing: only the granted scopes do (§9.7).
 */
class HostProviders(val profile: ProfileProvider? = null, val storage: StorageProvider? = null) {
    /** As `createNativeProviders` of the shared bundle knows them. */
    internal val names: List<String>
        get() = listOfNotNull("profile".takeIf { profile != null }, "storage".takeIf { storage != null })

    /** Takes one call of the kernel, which has decided everything else. */
    internal fun take(partition: StoragePartition, method: String, arguments: List<CharSequence>): HostCall {
        val outcome = CompletableFuture<List<CharSequence>>()
        return HostCall(outcome, begin = {
            start(partition, method, arguments.map(CharSequence::toString)).whenComplete { text, failure ->
                if (failure == null) outcome.complete(listOf(LongTexts.of(text))) else outcome.completeExceptionally(failure)
            }
        })
    }

    /** Starts the provider's method. The stage has the answer's text. */
    private fun start(partition: StoragePartition, method: String, arguments: List<String>): CompletionStage<String> =
        when (method) {
            "profile.get" -> checkNotNull(profile).get().thenApply { it.toJson() }
            // A key without a value answers null, which no mini app can store (§6.3).
            "storage.get" -> checkNotNull(storage).get(partition, arguments[0]).thenApply { it ?: "null" }
            "storage.set" -> change { checkNotNull(storage).set(partition, arguments[0], arguments[1]) }
            "storage.delete" -> change { checkNotNull(storage).delete(partition, arguments[0]) }
            else -> throw IllegalArgumentException("unknown provider call")
        }

    /** The kernel hears nothing of a change that is stored, and that there was no room for one that is not. */
    private fun change(start: () -> CompletionStage<*>): CompletionStage<String> {
        val stage = try {
            start()
        } catch (failure: Exception) {
            CompletableFuture.failedFuture<Any?>(failure)
        }
        return stage.thenRun { }.handle { _, failure ->
            when ((failure as? CompletionException)?.cause ?: failure) {
                null -> ""
                is StorageFullException -> "storageFull"
                else -> throw CompletionException(failure)
            }
        }
    }

    // `put` leaves out a member whose value is null.
    private fun Profile.toJson() = JSONObject().put("displayName", displayName).put("avatarUrl", avatarUrl).toString()
}
