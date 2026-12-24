package org.moonpool.android.bridge

import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletableFuture.completedFuture
import java.util.concurrent.CompletionStage
import java.util.concurrent.ConcurrentHashMap
import org.moonpool.android.host.Profile
import org.moonpool.android.host.ProfileProvider
import org.moonpool.android.host.StorageProvider

/** The sample host always has the same user. */
internal class SampleProfile(private val user: Profile) : ProfileProvider {
    override fun get(): CompletionStage<Profile> = completedFuture(user)
}

/**
 * The sample host's storage. An entry belongs to a mini app and a key, so no app
 * can reach another's (SPEC §6.3). One instance serves every Portal, each on a
 * thread of its own. The entries outlive the Portals and end with the process.
 */
internal class MemoryStorage : StorageProvider {
    private val entries = ConcurrentHashMap<Pair<String, String>, String>()

    override fun get(miniAppId: String, key: String): CompletionStage<String?> =
        completedFuture(entries[miniAppId to key])

    override fun set(miniAppId: String, key: String, value: String): CompletionStage<*> {
        entries[miniAppId to key] = value
        return DONE
    }

    override fun delete(miniAppId: String, key: String): CompletionStage<*> {
        entries.remove(miniAppId to key)
        return DONE
    }

    private companion object {
        val DONE: CompletableFuture<Unit> = completedFuture(Unit)
    }
}
