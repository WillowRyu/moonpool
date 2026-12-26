package org.moonpool.android.portal

import android.annotation.SuppressLint
import android.content.Context
import android.os.Handler
import android.os.Looper
import androidx.webkit.ProfileStore
import androidx.webkit.WebStorageCompat
import androidx.webkit.WebViewFeature
import org.json.JSONException
import org.json.JSONObject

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

/** How far the first registration of a store has come (SPEC §8.2). */
enum class StoreStage {
    /** The Profile is being made and emptied. No guest has used it. */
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
 */
data class StoredBinding(
    val id: String,
    val origin: String,
    val profileName: String,
    val eligibility: String,
    val stage: StoreStage,
)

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

    /**
     * Records [binding] and its Profile owner. False if they were not both
     * written; then what was recorded before still stands.
     */
    fun record(binding: StoredBinding): Boolean
}

/** A [RegistrationStore] in the host app's private SharedPreferences. */
class SharedPreferencesRegistrationStore(
    context: Context,
    name: String = "moonpool-portal-registrations",
) : RegistrationStore {
    private val preferences = context.getSharedPreferences(name, Context.MODE_PRIVATE)

    override fun bindingFor(id: String): StoredBinding? {
        val text = preferences.getString("app/$id", null) ?: return null
        return try {
            val json = JSONObject(text)
            // A record without a readable stage counts as confirmed, which permits the least.
            val stage = StoreStage.entries.find { it.name == json.optString("stage") } ?: StoreStage.CONFIRMED
            StoredBinding(id, json.getString("origin"), json.getString("profile"), json.optString("eligibility", ""), stage)
        } catch (corrupt: JSONException) {
            // An unreadable record is still a record: it conflicts, it is not absent.
            StoredBinding(id, "", "", "", StoreStage.CONFIRMED)
        }
    }

    override fun ownerOf(profileName: String): String? = preferences.getString("profile/$profileName", null)

    override fun record(binding: StoredBinding): Boolean {
        val json = JSONObject().put("origin", binding.origin).put("profile", binding.profileName)
            .put("eligibility", binding.eligibility).put("stage", binding.stage.name)
        val app = "app/${binding.id}"
        val profile = "profile/${binding.profileName}"
        val before = listOf(app, profile).associateWith { preferences.getString(it, null) }
        if (preferences.edit().putString(app, json.toString()).putString(profile, binding.id).commit()) return true
        // A failed commit still shows in memory, and the next successful one would write it. Null removes a key.
        preferences.edit().apply { before.forEach { (key, value) -> putString(key, value) } }.apply()
        return false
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

    abstract fun supported(): Boolean

    abstract fun exists(name: String): Boolean

    abstract fun create(name: String)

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

    override fun empty(name: String, done: () -> Unit) {
        val profile = checkNotNull(ProfileStore.getInstance().getProfile(name)) { "no such Profile" }
        WebStorageCompat.deleteBrowsingData(profile.webStorage, done)
    }
}

/**
 * SPEC §8.2: binds each exact app id to one persistent named Profile.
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
 * Nothing else is ever replaced, repaired or deleted here: a refusal preserves
 * every store. UI thread only.
 */
class PortalRegistry(
    private val store: RegistrationStore,
    private val profiles: ProfileDirectory = WebViewProfiles,
    private val emptyingLimitMs: Long = 10_000,
) {
    sealed interface Outcome {
        /** [created] is true if this process made the store. Guests of this process may have used it since. */
        class Bound(val identity: MiniAppIdentity, val created: Boolean) : Outcome

        class Refused(val refusal: Refusal) : Outcome
    }

    private val main = Handler(Looper.getMainLooper())

    /** Verifies the app's store. Makes none: [prepare] does that. */
    fun bind(identity: MiniAppIdentity): Outcome {
        if (!profiles.supported()) return Outcome.Refused(Refusal.UNSUPPORTED)
        val stored = store.bindingFor(identity.id)
        val owner = store.ownerOf(identity.profileName)
        val profileExists = profiles.exists(identity.profileName)

        if (stored == null) {
            // A first registration needs a verifiably unassigned store.
            if (owner != null) return Outcome.Refused(Refusal.BINDING_CONFLICT)
            return Outcome.Refused(if (profileExists) Refusal.UNVERIFIED_STORE else Refusal.STORE_NOT_PREPARED)
        }
        val expected = binding(identity, stored.stage)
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
        val made = identity.profileName in profiles.made
        if (stored.stage == StoreStage.UNCONFIRMED && !made && !store.record(binding(identity, StoreStage.CONFIRMED))) {
            return Outcome.Refused(Refusal.NOT_RECORDED)
        }
        return Outcome.Bound(identity, created = made)
    }

    /**
     * [bind]s the app, and makes its store first if a first registration may do
     * so. [result] runs exactly once, after this call has returned.
     */
    fun prepare(identity: MiniAppIdentity, result: (Outcome) -> Unit) {
        val outcome = bind(identity)
        if ((outcome as? Outcome.Refused)?.refusal != Refusal.STORE_NOT_PREPARED) {
            main.post { result(outcome) }
            return
        }
        val name = identity.profileName
        val waiter = Waiter(identity, result)
        main.postDelayed(waiter, emptyingLimitMs)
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
        // The record comes first, so that no Profile exists that nothing accounts for.
        if (!store.record(binding(identity, StoreStage.NEW))) {
            main.post { finish { Refusal.NOT_RECORDED } }
            return
        }
        try {
            if (!profiles.exists(name)) {
                // Also if this fails half-way: such a Profile is not one that a later process has found.
                profiles.made += name
                profiles.create(name)
            }
            profiles.empty(name) {
                finish { if (store.record(binding(identity, StoreStage.UNCONFIRMED))) null else Refusal.NOT_RECORDED }
            }
        } catch (_: RuntimeException) {
            // The record still says NEW, so the next attempt starts over.
            main.post { finish { Refusal.STORE_UNAVAILABLE } }
        }
    }

    /**
     * One caller of [prepare]. It is answered once, by the end of the emptying or
     * as a [Runnable] when its time is up, and nothing keeps its [result] after that.
     */
    private inner class Waiter(private val identity: MiniAppIdentity, private val result: (Outcome) -> Unit) :
        (Refusal?) -> Unit, Runnable {
        override fun invoke(refusal: Refusal?) {
            main.removeCallbacks(this)
            result(if (refusal == null) bind(identity) else Outcome.Refused(refusal))
        }

        override fun run() {
            profiles.emptying[identity.profileName]?.remove(this)
            result(Outcome.Refused(Refusal.STORE_UNAVAILABLE))
        }
    }

    private fun binding(identity: MiniAppIdentity, stage: StoreStage) =
        StoredBinding(identity.id, identity.origin, identity.profileName, PackageLoader.STORE_RULE, stage)
}
