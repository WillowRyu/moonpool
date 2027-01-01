package org.moonpool.android.host

import android.content.Context
import android.database.DatabaseUtils
import android.database.sqlite.SQLiteCursor
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteDatabaseCorruptException
import android.database.sqlite.SQLiteDiskIOException
import android.database.sqlite.SQLiteFullException
import android.system.ErrnoException
import android.system.Os
import android.system.OsConstants
import android.util.Log
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.util.concurrent.CancellationException
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionStage
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.ThreadPoolExecutor
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

/**
 * The library's own [StorageProvider]. What a mini app was told is stored stays on this device until the mini app
 * replaces or deletes it, or the host app erases it (SPEC §6.3, ADR 0053). A process has one instance.
 *
 * Keys and values are octets there, because SQLite changes some characters of a text when it reads it.
 * Each [StoragePartition] has a file and a queue of its own, so an app that writes without pause, or whose
 * file is damaged, does not hold up another one. A file has room for 10 MiB. No backup contains it. It is open from
 * the first call until the last Portal of the app that is there for the account has ended.
 *
 * @param onFailure hears of each call that failed for another reason than a lack of room, on the thread of its
 *   queue. The mini app learns only that the call failed. A damaged file is neither deleted nor replaced: all
 *   further calls fail until the host app erases the data.
 */
class DeviceStorage(
    context: Context,
    private val onFailure: (StoragePartition, Exception) -> Unit,
) : StorageProvider {
    private val root = context.noBackupFilesDir
    private val directory = File(root, "moonpool/values")

    /** Those that this process has used, by the names of their files. */
    private val files = HashMap<String, Values>()

    override fun get(partition: StoragePartition, key: String): CompletionStage<String?> = call(partition) { database ->
        // Only a query that is made here can be asked for octets.
        val bound = SQLiteDatabase.CursorFactory { _, driver, table, query ->
            query.bindBlob(1, octets(key))
            SQLiteCursor(driver, table, query)
        }
        database.rawQueryWithFactory(bound, "SELECT value FROM entries WHERE key = ?1", null, "entries").use {
            if (it.moveToFirst()) String(it.getBlob(0)) else null
        }
    }

    override fun set(partition: StoragePartition, key: String, value: String): CompletionStage<*> = call(partition) { database ->
        val statement = "INSERT INTO entries VALUES (?1, ?2) ON CONFLICT (key) DO UPDATE SET value = excluded.value"
        database.compileStatement(statement).use {
            it.bindBlob(1, octets(key))
            it.bindBlob(2, value.toByteArray())
            it.executeUpdateDelete()
        }
    }

    override fun delete(partition: StoragePartition, key: String): CompletionStage<*> = call(partition) { database ->
        database.compileStatement("DELETE FROM entries WHERE key = ?1").use {
            it.bindBlob(1, octets(key))
            it.executeUpdateDelete()
        }
    }

    override fun release(partition: StoragePartition) {
        synchronized(files) { files[nameOf(partition)] }?.release()
    }

    override fun eraseApp(miniAppId: String): CompletionStage<*> = "${digest(miniAppId)}-".let { app -> erase { it.startsWith(app) } }

    override fun eraseAccount(account: String): CompletionStage<*> = "-${digest(account)}".let { own -> erase { it.endsWith(own) } }

    /** What a mini app has asked for and still waits is not carried out any more. */
    private fun erase(concerns: (String) -> Boolean): CompletionStage<*> = CompletableFuture.supplyAsync {
        // SQLite has more than one file for each database, and an interrupted erasing can have left any of them.
        val stored = names().map { it.substringBefore(ENDING) }
        synchronized(files) { files.keys + stored }.filter(concerns).map(::valuesOf)
    }.thenCompose { all ->
        CompletableFuture.allOf(*all.map { it.erase() }.toTypedArray())
    }.thenRunAsync { if (directory.isDirectory) flush(directory) }

    private fun <T> call(partition: StoragePartition, work: (SQLiteDatabase) -> T): CompletionStage<T> {
        val values = valuesOf(nameOf(partition))
        return values.whenItsTurnComes {
            try {
                work(values.database())
            } catch (failure: Exception) {
                if (failure is SQLiteFullException || (failure is SQLiteDiskIOException || failure is IOException) && !hasRoom()) {
                    throw StorageFullException(failure)
                }
                if (failure is SQLiteDatabaseCorruptException) values.damage = failure
                tell(partition, failure)
                throw failure
            }
        }
    }

    /** All files. That the directory cannot be read does not mean that there are none. */
    private fun names(): List<String> =
        directory.list()?.asList() ?: if (directory.exists()) throw IOException("the values cannot be listed") else emptyList()

    /** On a full device SQLite does not always say so: that depends on which of its files it cannot enlarge. */
    private fun hasRoom(): Boolean {
        val trial = File(root, "moonpool-room")
        return try {
            val opened = Os.open(trial.path, OsConstants.O_CREAT or OsConstants.O_RDWR, OsConstants.S_IRUSR or OsConstants.S_IWUSR)
            try {
                Os.posix_fallocate(opened, 0, ROOM_OCTETS)
            } finally {
                Os.close(opened)
            }
            true
        } catch (failure: ErrnoException) {
            // The second is the limit of the device for one app.
            failure.errno != OsConstants.ENOSPC && failure.errno != OsConstants.EDQUOT
        } finally {
            trial.delete()
        }
    }

    private fun tell(partition: StoragePartition, failure: Exception) = try {
        onFailure(partition, failure)
    } catch (own: Exception) {
        Log.e("Moonpool", "the host's listener failed", own)
    }

    private fun nameOf(partition: StoragePartition) = "${digest(partition.miniAppId)}-${digest(partition.account)}"

    private fun valuesOf(name: String) = synchronized(files) { files.getOrPut(name) { Values(File(directory, name + ENDING)) } }

    /** The directory is there, and a loss of power cannot take it back. */
    private val made by lazy {
        if (!directory.mkdirs() && !directory.isDirectory) throw IOException("no directory for the values")
        // A directory is an entry of the one above it.
        generateSequence(directory.parentFile) { it.parentFile }.take(2).forEach(::flush)
    }

    /** One file. Only [whenItsTurnComes], [release] and [erase] are called outside of its queue. */
    private inner class Values(private val file: File) {
        private val queue = ThreadPoolExecutor(1, 1, 5, TimeUnit.SECONDS, LinkedBlockingQueue()) { Thread(it, "MoonpoolStorage") }
            .apply { allowCoreThreadTimeOut(true) }
        private var opened: SQLiteDatabase? = null

        /** How often the file was to be erased. A mini app that asks without pause must not hold that up. */
        private val erasings = AtomicInteger()

        /** Set once SQLite has found the file damaged. */
        var damage: SQLiteDatabaseCorruptException? = null

        /** Whatever gets here is carried out, also if its document has ended (SPEC §5.2), but not after an [erase]. */
        fun <T> whenItsTurnComes(work: () -> T): CompletableFuture<T> {
            val before = erasings.get()
            return enqueue { if (erasings.get() == before) work() else throw CancellationException("the values are erased") }
        }

        private fun <T> enqueue(work: () -> T): CompletableFuture<T> {
            val answer = CompletableFuture<T>()
            queue.execute {
                try {
                    answer.complete(work())
                } catch (failure: Exception) {
                    answer.completeExceptionally(failure)
                }
            }
            return answer
        }

        fun database(): SQLiteDatabase {
            damage?.let { throw it }
            opened?.let { return it }
            made
            val database = SQLiteDatabase.openDatabase(file, PARAMETERS)
            try {
                val pages = FILE_OCTETS / database.pageSize
                database.beginTransactionNonExclusive()
                try {
                    // SQLite keeps this limit for one connection only. Android opens several, but it writes with the one of
                    // a transaction. `execPerConnectionSQL` refuses a statement with an answer before Android 13.
                    DatabaseUtils.longForQuery(database, "PRAGMA max_page_count = $pages", null)
                    database.execSQL("CREATE TABLE IF NOT EXISTS entries (key BLOB PRIMARY KEY NOT NULL, value BLOB NOT NULL) WITHOUT ROWID")
                    database.setTransactionSuccessful()
                } finally {
                    database.endTransaction()
                }
            } catch (failure: Exception) {
                database.close()
                throw failure
            }
            opened = database
            return database
        }

        /** The next call opens the file again. */
        fun release() {
            enqueue(::close)
        }

        private fun close() = opened.also { opened = null }?.close()

        fun erase(): CompletableFuture<Unit> {
            erasings.incrementAndGet()
            return enqueue {
                close()
                damage = null
                SQLiteDatabase.deleteDatabase(file)
                // It answers whether there was anything to delete.
                if (names().any { it.startsWith(file.name) }) throw IOException("the values are still there")
            }
        }
    }

    private companion object {
        const val ENDING = ".db"

        /** ADR 0053: provisional, until T53 sets the limits. */
        const val FILE_OCTETS = 10L * 1024 * 1024

        /** Enough for the largest change with everything that SQLite needs beside it. */
        const val ROOM_OCTETS = 4L * 1024 * 1024

        val PARAMETERS: SQLiteDatabase.OpenParams = SQLiteDatabase.OpenParams.Builder()
            .addOpenFlags(SQLiteDatabase.CREATE_IF_NECESSARY)
            // Each change is flushed before it counts as done.
            .setJournalMode(SQLiteDatabase.JOURNAL_MODE_WAL).setSynchronousMode(SQLiteDatabase.SYNC_MODE_FULL)
            // Android's own handler would delete a damaged file and go on with an empty one.
            .setErrorHandler { }
            .build()

        /** The UTF-16 units of a key. As text, SQLite could take two keys for the same one. */
        fun octets(key: String) = ByteArray(2 * key.length) { (key[it / 2].code shr 8 * (1 - it % 2)).toByte() }

        fun digest(text: String) =
            MessageDigest.getInstance("SHA-256").digest(text.toByteArray()).joinToString("") { "%02x".format(it) }

        /** Without this a loss of power could undo that a file or directory was made or deleted in [directory]. */
        fun flush(directory: File) {
            val opened = Os.open(directory.path, OsConstants.O_RDONLY, 0)
            try {
                Os.fsync(opened)
            } finally {
                Os.close(opened)
            }
        }
    }
}
