package org.moonpool.android.portal

import android.annotation.SuppressLint
import android.content.Context
import android.os.Handler
import android.os.Looper
import androidx.webkit.ProfileStore
import androidx.webkit.WebStorageCompat
import androidx.webkit.WebViewFeature
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionStage
import org.json.JSONException
import org.json.JSONObject
import org.moonpool.android.http.NativeSessions

/**
 * Why a Portal was not opened or has ended. Every refusal leaves existing data in place.
 * A refusal with [retiresStore] concerns the app's store itself, so it also
 * retires every live Portal bound to that store (SPEC §8.2.2).
 */
enum class Refusal(val retiresStore: Boolean = false) {
    INVALID_ID,
    INVALID_PACKAGE_ROOT,

    /** SPEC §8.5: a remote image has a malformed or repeated entry. */
    INVALID_IMAGE_REGISTRATION,

    /** SPEC §8.6: a service is not an HTTPS origin in its canonical spelling. */
    INVALID_SERVICE_REGISTRATION,

    /** SPEC §8.5: a remote image's path is a file or directory of the package, or should be its entry. */
    IMAGE_ROUTE_CONFLICT,
    MANIFEST_UNREADABLE,
    MANIFEST_INVALID,
    MANIFEST_MISMATCH,
    ENTRY_UNREPRESENTABLE,

    /** SPEC §5.2: the app does not target the native protocol profile. */
    PROTOCOL_UNSUPPORTED,

    /**
     * SPEC §3.1: this WebView cannot give the guest a channel restricted to its
     * origin, or the packaged script of the channel is not the one that was built.
     */
    BRIDGE_UNSUPPORTED,

    /** The Portal's private host runtime did not start, or it ended while the Portal was live. */
    HOST_RUNTIME_FAILED,

    /**
     * This Portal's private host runtime used too much memory, for what its own mini app sent or asked
     * for. The engine has ended with every Portal, and the others end as [HOST_RUNTIME_FAILED]. The
     * app can do it again, so do not open it again without asking the user.
     */
    HOST_MEMORY_EXCEEDED,

    /** SPEC §9.2: the mini app tried to leave its own origin, or to show something else in a frame or by a form. */
    NAVIGATION_FORBIDDEN,

    /**
     * The process that ran the app's pages has ended: they failed, or the system needed the
     * memory. It ends every Portal of the app, and the app can be opened again at once.
     */
    RENDERER_GONE,

    /**
     * SPEC §8.2: a Portal of the app is open or being prepared for another account. It goes on. Close it first:
     * opening the app for the next account deletes what its pages have stored for this one.
     */
    OTHER_ACCOUNT_OPEN,

    /** The host app has erased the data of this mini app or account ([PortalWeb.erase]). */
    DATA_ERASED,

    /**
     * An erasing that concerns this app or account has not ended, because a part of it failed. Nothing opens
     * before it has. It can be repeated, and goes on in a later process.
     */
    ERASING_UNFINISHED,

    /** This WebView has no named Profiles, or cannot empty one (SPEC §8.2). */
    UNSUPPORTED,

    /** The app's Profile exists, but no record says how it came to be. */
    UNVERIFIED_STORE(retiresStore = true),

    /** The app has no store that a guest may use yet. [PortalWeb.prepareStore] makes one. */
    STORE_NOT_PREPARED(retiresStore = true),

    /** WebView failed to make or empty the new store, or did not finish in time. A later attempt may succeed. */
    STORE_UNAVAILABLE(retiresStore = true),

    /** A store that a later process had found is gone. It is never made again. */
    STORE_MISSING(retiresStore = true),
    BINDING_CONFLICT(retiresStore = true),
    NOT_RECORDED(retiresStore = true),

    /** SPEC §8.4: the record does not show that the store only ever ran under the loader's policy. */
    STORE_INELIGIBLE(retiresStore = true),
    PROFILE_NOT_APPLIED,

    /** SPEC §8.2.2: cookie deny could not be installed and read back. */
    POLICY_UNVERIFIED(retiresStore = true),

    /** SPEC §8.2.2: deny installed earlier in this process is no longer in force. */
    POLICY_LOST(retiresStore = true),

    /** SPEC §8.2.2: the store holds at least one cookie. */
    COOKIES_PRESENT(retiresStore = true),

    /** SPEC §8.2.2: the presence check gave no answer, which counts as unknown. */
    COOKIE_CHECK_FAILED(retiresStore = true),
}

/** How far the registration of a store has come (SPEC §8.2). */
enum class StoreStage {
    /** No guest may use the Profile before it has been made and emptied, together with the app's native session. */
    NEW,

    /** Guests may use the Profile, but WebView still forgets it if the process dies soon. */
    UNCONFIRMED,

    /** A later process has found the Profile. */
    CONFIRMED,
}

/**
 * The persisted assignment of one exact app id to its origin and Profile.
 * [eligibility] names the loader rule the store was created under
 * ([PackageLoader.STORE_RULE]); it is empty in a record without one.
 * [account] is the [HostAccount.key] of the one whose data the store and the native session may hold,
 * [NOBODY] if both are empty, and null if nobody can tell.
 */
data class StoredBinding(
    val id: String,
    val origin: String,
    val profileName: String,
    val eligibility: String,
    val stage: StoreStage,
    val account: String?,
) {
    companion object {
        const val NOBODY = ""
    }
}

/** Data that the host app wants to have erased (SPEC §8.2). */
sealed interface Erasing {
    /** Everything that one mini app has stored, for all accounts. */
    data class App(val id: String) : Erasing {
        init {
            require(MiniAppIdentity.isValidId(id)) { "not a SPEC §7 mini app id" }
        }
    }

    /** Everything that all mini apps have stored for the account with this [HostAccount.key]. */
    data class Account(val key: String) : Erasing {
        constructor(account: HostAccount) : this(account.key)
    }
}

/**
 * Trusted registration data. Implementations must write durably before
 * returning. The records belong to one WebView data directory: a process with
 * another one (`setDataDirectorySuffix`) needs records of its own, because it
 * finds none of these Profiles.
 */
interface RegistrationStore {
    fun bindingFor(id: String): StoredBinding?

    /** The app id recorded as owning [profileName], if any. */
    fun ownerOf(profileName: String): String?

    /** Those of all apps. */
    fun bindings(): List<StoredBinding>

    /**
     * Records [binding] and its Profile owner. False if they were not both
     * written; then what was recorded before still stands.
     */
    fun record(binding: StoredBinding): Boolean

    /** The erasings that have begun and not ended, also in an earlier process. */
    fun erasings(): Set<Erasing>

    /** Records that [erasing] has begun. False if that was not written. */
    fun begin(erasing: Erasing): Boolean

    /** Records in one step that [erasing] has ended and has left [bindings]. False if nothing of it was written. */
    fun end(erasing: Erasing, bindings: List<StoredBinding>): Boolean
}

/** A [RegistrationStore] in the host app's private SharedPreferences. */
class SharedPreferencesRegistrationStore(
    context: Context,
    name: String = "moonpool-portal-registrations",
) : RegistrationStore {
    private val preferences = context.getSharedPreferences(name, Context.MODE_PRIVATE)

    override fun bindingFor(id: String): StoredBinding? {
        val text = preferences.getString(APP + id, null) ?: return null
        return try {
            val json = JSONObject(text)
            // A record without a readable stage counts as confirmed, which permits the least.
            val stage = StoreStage.entries.find { it.name == json.optString("stage") } ?: StoreStage.CONFIRMED
            val account = if (json.has("account")) json.getString("account") else null
            StoredBinding(
                id, json.getString("origin"), json.getString("profile"), json.optString("eligibility", ""), stage, account,
            )
        } catch (corrupt: JSONException) {
            // An unreadable record is still a record: it conflicts, it is not absent.
            StoredBinding(id, "", "", "", StoreStage.CONFIRMED, null)
        }
    }

    override fun ownerOf(profileName: String): String? = preferences.getString(PROFILE + profileName, null)

    override fun bindings() = named(APP).mapNotNull(::bindingFor)

    override fun record(binding: StoredBinding) = commit(entriesOf(binding))

    override fun erasings(): Set<Erasing> =
        named(ERASING_APP).mapTo(HashSet<Erasing>(), Erasing::App) + named(ERASING_ACCOUNT).map(Erasing::Account)

    override fun begin(erasing: Erasing) = commit(mapOf(nameOf(erasing) to "begun"))

    override fun end(erasing: Erasing, bindings: List<StoredBinding>) =
        commit(bindings.fold(mapOf(nameOf(erasing) to null)) { entries, binding -> entries + entriesOf(binding) })

    private fun entriesOf(binding: StoredBinding): Map<String, String?> {
        // `put` leaves out a member whose value is null.
        val json = JSONObject().put("origin", binding.origin).put("profile", binding.profileName)
            .put("eligibility", binding.eligibility).put("stage", binding.stage.name).put("account", binding.account)
        return mapOf(APP + binding.id to json.toString(), PROFILE + binding.profileName to binding.id)
    }

    private fun nameOf(erasing: Erasing) = when (erasing) {
        is Erasing.App -> ERASING_APP + erasing.id
        is Erasing.Account -> ERASING_ACCOUNT + erasing.key
    }

    private fun named(prefix: String) = preferences.all.keys.filter { it.startsWith(prefix) }.map { it.removePrefix(prefix) }

    /** Writes all [entries] or none. Null removes one. */
    private fun commit(entries: Map<String, String?>): Boolean {
        val before = entries.keys.associateWith { preferences.getString(it, null) }
        fun put(values: Map<String, String?>) = preferences.edit().apply { values.forEach { (key, value) -> putString(key, value) } }
        if (put(entries).commit()) return true
        // A failed commit still shows in memory, and the next successful one would write it.
        put(before).apply()
        return false
    }

    private companion object {
        const val APP = "app/"
        const val PROFILE = "profile/"
        const val ERASING_APP = "erasing/app/"
        const val ERASING_ACCOUNT = "erasing/account/"
    }
}

/**
 * The WebView Profiles of this app. One instance stands for one process,
 * because WebView keeps a new Profile in memory at first. UI thread only.
 */
abstract class ProfileDirectory {
    /** The Profiles this process made. If it dies soon, the next one may not find them. */
    internal val made = HashSet<String>()

    /** Who waits for each Profile that is being emptied. They hear why it cannot be used, or null. */
    internal val emptying = HashMap<String, ArrayList<(Refusal?) -> Unit>>()

    /** The same for the erasings, in the order in which they are carried out. Only the first is under way. */
    internal val erasing = LinkedHashMap<Erasing, ArrayList<(Refusal?) -> Unit>>()

    abstract fun supported(): Boolean

    abstract fun exists(name: String): Boolean

    abstract fun create(name: String)

    /** Ends every Portal that uses the Profile, also those that are being prepared. */
    abstract fun retire(name: String, refusal: Refusal)

    /** Runs [then] on the UI thread once no page of an ended Portal can write into the Profile any more. */
    abstract fun whenPagesAreGone(name: String, then: () -> Unit)

    /**
     * Deletes everything that websites have stored in an existing Profile, then
     * runs [done] on the UI thread. WebView does not say whether a part failed.
     */
    abstract fun empty(name: String, done: () -> Unit)
}

/**
 * The platform [ProfileDirectory]: androidx.webkit's [ProfileStore].
 * [PortalRegistry] calls [supported] before any other member.
 */
@SuppressLint("RequiresFeature")
object WebViewProfiles : ProfileDirectory() {
    override fun supported() = WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE) &&
        WebViewFeature.isFeatureSupported(WebViewFeature.DELETE_BROWSING_DATA)

    override fun exists(name: String) = name in ProfileStore.getInstance().allProfileNames

    override fun create(name: String) {
        ProfileStore.getInstance().getOrCreateProfile(name)
    }

    override fun retire(name: String, refusal: Refusal) = StoreGate.forProfile(name).end(refusal)

    override fun whenPagesAreGone(name: String, then: () -> Unit) = StoreGate.forProfile(name).whenPagesAreGone(then)

    override fun empty(name: String, done: () -> Unit) {
        val profile = checkNotNull(ProfileStore.getInstance().getProfile(name)) { "no such Profile" }
        WebStorageCompat.deleteBrowsingData(profile.webStorage, done)
    }
}

/**
 * SPEC §8.2: binds each exact app id to one persistent named Profile, and that to one account of the host app at
 * a time.
 *
 * A first registration needs an app without a record and a Profile that neither
 * exists nor has an owner. It is complete only when a later process has found
 * the Profile again, since WebView forgets a new one if the host app dies
 * within its first seconds. Until then a missing Profile is made again. From
 * then on the record, the Profile owner and the Profile must all be there and
 * agree. The record must also carry the current store rule (SPEC §8.4).
 *
 * WebView gives the directory of a forgotten Profile, with its files, to the next
 * new one. So [prepare] empties every Profile that it makes, and the record
 * tells whether that was finished before a guest could use it.
 *
 * [prepare] for another account than the recorded one deletes what the pages and the native
 * session of the app have stored, and [erase] deletes what the host app names (ADR 0054). Nothing else is ever
 * replaced, repaired or deleted here: a refusal preserves every store. UI thread only.
 *
 * @param sessions those of the native services of this host app
 */
class PortalRegistry(
    private val store: RegistrationStore,
    internal val sessions: NativeSessions,
    private val profiles: ProfileDirectory = WebViewProfiles,
    private val limitMs: Long = 10_000,
) {
    sealed interface Outcome {
        /** [created] is true if this process made the store. Guests of this process may have used it since. */
        class Bound(val identity: MiniAppIdentity, val created: Boolean) : Outcome

        class Refused(val refusal: Refusal) : Outcome
    }

    private val main = Handler(Looper.getMainLooper())

    /** Verifies the app's store for [account]. Makes and empties none: [prepare] does that. */
    fun bind(identity: MiniAppIdentity, account: HostAccount): Outcome {
        if (!profiles.supported()) return Outcome.Refused(Refusal.UNSUPPORTED)
        val stored = store.bindingFor(identity.id)
        if (store.erasings().any { it.concerns(identity, account, stored) }) {
            return Outcome.Refused(Refusal.ERASING_UNFINISHED)
        }
        val owner = store.ownerOf(identity.profileName)
        val profileExists = profiles.exists(identity.profileName)

        if (stored == null) {
            // A first registration needs a verifiably unassigned store.
            if (owner != null) return Outcome.Refused(Refusal.BINDING_CONFLICT)
            return Outcome.Refused(if (profileExists) Refusal.UNVERIFIED_STORE else Refusal.STORE_NOT_PREPARED)
        }
        val expected = binding(identity, stored.stage, stored.account)
        if (stored.copy(eligibility = expected.eligibility) != expected || owner != identity.id) {
            return Outcome.Refused(Refusal.BINDING_CONFLICT)
        }
        if (stored.stage == StoreStage.NEW) return Outcome.Refused(Refusal.STORE_NOT_PREPARED)
        if (!profileExists) {
            // Never recreate a store that a later process had found.
            val complete = stored.stage == StoreStage.CONFIRMED
            return Outcome.Refused(if (complete) Refusal.STORE_MISSING else Refusal.STORE_NOT_PREPARED)
        }
        // A store from before the rule, or under another one, may hold a service worker.
        if (stored.eligibility != expected.eligibility) return Outcome.Refused(Refusal.STORE_INELIGIBLE)
        if (stored.account != account.key) return Outcome.Refused(Refusal.STORE_NOT_PREPARED)
        val made = identity.profileName in profiles.made
        if (stored.stage == StoreStage.UNCONFIRMED && !made &&
            !store.record(binding(identity, StoreStage.CONFIRMED, account.key))
        ) {
            return Outcome.Refused(Refusal.NOT_RECORDED)
        }
        return Outcome.Bound(identity, created = made)
    }

    /**
     * [bind]s the app, and makes its store first if a first registration may do so. A store of
     * another account is emptied first, so no Portal may be using it. [result] runs exactly
     * once, after this call has returned. The app's native session has been loaded then.
     */
    fun prepare(identity: MiniAppIdentity, account: HostAccount, result: (Outcome) -> Unit) {
        val stored = store.bindingFor(identity.id)
        // An erasing that failed, or that an earlier process has left, is not under way.
        profiles.erasing.entries.find { it.key.concerns(identity, account, stored) }?.let { (_, waiters) ->
            waiters += Waiter(Refusal.ERASING_UNFINISHED) { refusal ->
                if (refusal == null) prepare(identity, account, result) else result(Outcome.Refused(refusal))
            }
            return
        }
        val outcome = bind(identity, account)
        if ((outcome as? Outcome.Refused)?.refusal != Refusal.STORE_NOT_PREPARED) {
            if (outcome is Outcome.Refused) main.post { result(outcome) } else loaded(identity) { result(bind(identity, account)) }
            return
        }
        val name = identity.profileName
        val waiter = Waiter(Refusal.STORE_UNAVAILABLE) { refusal ->
            if (refusal == null) loaded(identity) { result(bind(identity, account)) } else result(Outcome.Refused(refusal))
        }
        // A second emptying could end after a guest of the first one has stored something.
        profiles.emptying[name]?.let {
            it += waiter
            return
        }
        val waiters = arrayListOf<(Refusal?) -> Unit>(waiter)
        profiles.emptying[name] = waiters
        fun finish(refusal: () -> Refusal?) {
            // Only the end of this emptying counts, and only once.
            if (profiles.emptying[name] !== waiters) return
            val reason = refusal()
            profiles.emptying -= name
            waiters.forEach { it(reason) }
        }
        // The record comes first, so that no Profile exists that nothing accounts for. Until the end it names
        // whose data is still there. In a new Profile that is unknown.
        if (!store.record(binding(identity, StoreStage.NEW, stored?.account))) {
            main.post { finish { Refusal.NOT_RECORDED } }
            return
        }
        empty(identity) { emptied ->
            finish {
                when {
                    // The record still says NEW, so the next attempt starts over.
                    !emptied -> Refusal.STORE_UNAVAILABLE
                    store.record(binding(identity, StoreStage.UNCONFIRMED, account.key)) -> null
                    else -> Refusal.NOT_RECORDED
                }
            }
        }
    }

    /**
     * Erases what the host app names, also if the app's store is missing, unsuitable or in conflict with its record. An app
     * that it concerns does not open from here on until all is done, also not in a later process. [values] deletes
     * the stored values. [result] runs exactly once, after this call has returned: null means that everything is gone.
     */
    fun erase(erasing: Erasing, values: () -> CompletionStage<*>, result: (Refusal?) -> Unit) {
        if (!profiles.supported()) {
            main.post { result(Refusal.UNSUPPORTED) }
            return
        }
        val waiter = Waiter(Refusal.ERASING_UNFINISHED, result)
        profiles.erasing[erasing]?.let {
            it += waiter
            return
        }
        // Two at a time could empty the same store, one of them after a guest has come back.
        val before = profiles.erasing.values.lastOrNull()
        val waiters = arrayListOf<(Refusal?) -> Unit>(waiter)
        profiles.erasing[erasing] = waiters
        fun finish(refusal: Refusal?) {
            profiles.erasing -= erasing
            waiters.forEach { it(refusal) }
        }
        // Durable first: whatever happens from here on, a later process knows it.
        if (!store.begin(erasing)) {
            main.post { finish(Refusal.NOT_RECORDED) }
            return
        }
        if (before == null) carryOut(erasing, values, ::finish) else before.add(0) { carryOut(erasing, values, ::finish) }
    }

    /** The erasings that have begun and are not under way, because a part failed or a process ended. */
    fun unfinished(): Set<Erasing> = store.erasings() - profiles.erasing.keys

    private fun carryOut(erasing: Erasing, values: () -> CompletionStage<*>, finish: (Refusal?) -> Unit) {
        val concerned = when (erasing) {
            is Erasing.App -> listOf(MiniAppIdentity.of(erasing.id))
            is Erasing.Account -> store.bindings().filter { it.mayHoldDataOf(erasing.key) }.map { MiniAppIdentity.of(it.id) }
        }
        val (known, unknown) = concerned.partition { store.bindingFor(it.id) != null || profiles.exists(it.profileName) }
        for (identity in concerned) {
            val name = identity.profileName
            // Whoever waits for the store of one of them hears that it goes away.
            profiles.emptying.remove(name)?.toList()?.forEach { it(Refusal.DATA_ERASED) }
            profiles.retire(name, Refusal.DATA_ERASED)
        }
        var open = concerned.size + 1
        var complete = true
        fun ended(success: Boolean) {
            complete = complete && success
            open -= 1
            if (open > 0) return
            finish(
                when {
                    !complete -> Refusal.ERASING_UNFINISHED
                    store.end(erasing, known.map { binding(it, StoreStage.NEW, StoredBinding.NOBODY) }) -> null
                    else -> Refusal.NOT_RECORDED
                },
            )
        }
        for (identity in known) empty(identity, ::ended)
        for (identity in unknown) onMain(sessions.of(identity.id)::erase, ::ended)
        onMain(values, ::ended)
    }

    /**
     * Deletes everything that the app's pages and its native session have stored, and then runs [done] with
     * whether that worked. WebView gives what a lost Profile has left to the next new one, so a missing one is made.
     */
    private fun empty(identity: MiniAppIdentity, done: (Boolean) -> Unit) = onMain(sessions.of(identity.id)::erase) { erased ->
        val name = identity.profileName
        if (!erased) return@onMain done(false)
        profiles.whenPagesAreGone(name) {
            try {
                if (!profiles.exists(name)) {
                    // Also if this fails half-way: such a Profile is not one that a later process has found.
                    profiles.made += name
                    profiles.create(name)
                }
                profiles.empty(name) { done(true) }
            } catch (_: RuntimeException) {
                done(false)
            }
        }
    }

    private fun loaded(identity: MiniAppIdentity, then: () -> Unit) = onMain(sessions.of(identity.id)::load) { then() }

    /** Starts [work] and tells [done] on the UI thread, after this call has returned, whether it succeeded. */
    private fun onMain(work: () -> CompletionStage<*>, done: (Boolean) -> Unit) {
        val stage = try {
            work()
        } catch (failure: Exception) {
            CompletableFuture.failedFuture<Any?>(failure)
        }
        stage.thenRun { }.whenComplete { _, failure -> main.post { done(failure == null) } }
    }

    /**
     * One caller of [prepare] or [erase]. It is answered once, by the end of the work or, when its time is
     * up, with [late], and nothing keeps its [result] after that.
     */
    private inner class Waiter(private val late: Refusal, result: (Refusal?) -> Unit) : (Refusal?) -> Unit, Runnable {
        private var result: ((Refusal?) -> Unit)? = result

        init {
            main.postDelayed(this, limitMs)
        }

        override fun invoke(refusal: Refusal?) {
            main.removeCallbacks(this)
            result?.also { result = null }?.invoke(refusal)
        }

        override fun run() = invoke(late)
    }

    private fun binding(identity: MiniAppIdentity, stage: StoreStage, account: String?) =
        StoredBinding(identity.id, identity.origin, identity.profileName, PackageLoader.STORE_RULE, stage, account)

    /** Whether the app must not be opened for [account] before this has ended. */
    private fun Erasing.concerns(identity: MiniAppIdentity, account: HostAccount, stored: StoredBinding?) = when (this) {
        is Erasing.App -> id == identity.id
        is Erasing.Account -> key == account.key || stored?.mayHoldDataOf(key) == true
    }

    private fun StoredBinding.mayHoldDataOf(key: String) = account == key || account == null
}
