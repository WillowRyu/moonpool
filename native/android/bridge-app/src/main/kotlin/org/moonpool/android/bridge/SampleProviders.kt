package org.moonpool.android.bridge

import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletableFuture.completedFuture
import java.util.concurrent.CompletionStage
import java.util.concurrent.ConcurrentHashMap
import org.moonpool.android.host.Profile
import org.moonpool.android.host.ProfileProvider
import org.moonpool.android.host.StoragePartition
import org.moonpool.android.host.StorageProvider
import org.moonpool.android.portal.HostAccount

/** The sample host always has the same user. */
internal class SampleProfile(private val user: Profile) : ProfileProvider {
    override fun get(): CompletionStage<Profile> = completedFuture(user)
}

/** The library's rules without a device: each entry belongs to a partition and a key, and all end with the process. */
internal class MemoryStorage : StorageProvider {
    private val entries = ConcurrentHashMap<Pair<StoragePartition, String>, String>()

    /** What [app] has stored in a host without accounts. */
    operator fun get(app: String, key: String) = entries[partition(app) to key]

    operator fun set(app: String, key: String, value: String) {
        entries[partition(app) to key] = value
    }

    private fun partition(app: String) = StoragePartition(app, HostAccount.NONE.key)

    override fun get(partition: StoragePartition, key: String): CompletionStage<String?> =
        completedFuture(entries[partition to key])

    override fun set(partition: StoragePartition, key: String, value: String): CompletionStage<*> {
        entries[partition to key] = value
        return DONE
    }

    override fun delete(partition: StoragePartition, key: String): CompletionStage<*> {
        entries.remove(partition to key)
        return DONE
    }

    override fun eraseApp(miniAppId: String) = erase { it.miniAppId == miniAppId }

    override fun eraseAccount(account: String) = erase { it.account == account }

    private fun erase(concerns: (StoragePartition) -> Boolean): CompletionStage<*> {
        entries.keys.removeIf { concerns(it.first) }
        return DONE
    }

    private companion object {
        val DONE: CompletableFuture<Unit> = completedFuture(Unit)
    }
}
