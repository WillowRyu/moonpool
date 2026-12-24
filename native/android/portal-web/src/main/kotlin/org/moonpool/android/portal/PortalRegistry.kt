package org.moonpool.android.portal

import android.annotation.SuppressLint
import android.content.Context
import androidx.webkit.ProfileStore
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
    UNSUPPORTED,
    UNVERIFIED_STORE(retiresStore = true),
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

/**
 * The persisted assignment of one exact app id to its origin and Profile.
 * [eligibility] names the loader rule the store was created under
 * ([PackageLoader.STORE_RULE]); it is empty in a record without one.
 */
data class StoredBinding(val id: String, val origin: String, val profileName: String, val eligibility: String)

/** Trusted registration data. Implementations must write durably before returning. */
interface RegistrationStore {
    fun bindingFor(id: String): StoredBinding?

    /** The app id recorded as owning [profileName], if any. */
    fun ownerOf(profileName: String): String?

    /** Records [binding] and its Profile owner; false if they were not both written. */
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
            StoredBinding(id, json.getString("origin"), json.getString("profile"), json.optString("eligibility", ""))
        } catch (corrupt: JSONException) {
            // An unreadable record is still a record: it conflicts, it is not absent.
            StoredBinding(id, "", "", "")
        }
    }

    override fun ownerOf(profileName: String): String? = preferences.getString("profile/$profileName", null)

    override fun record(binding: StoredBinding): Boolean {
        val json = JSONObject().put("origin", binding.origin).put("profile", binding.profileName)
            .put("eligibility", binding.eligibility)
        return preferences.edit()
            .putString("app/${binding.id}", json.toString())
            .putString("profile/${binding.profileName}", binding.id)
            .commit()
    }
}

/** The WebView Profiles that exist in this app. Call on the UI thread. */
interface ProfileDirectory {
    fun supported(): Boolean

    fun exists(name: String): Boolean

    fun create(name: String)
}

/**
 * The platform [ProfileDirectory]: androidx.webkit's [ProfileStore].
 * [PortalRegistry.bind] calls [supported] before any other member.
 */
@SuppressLint("RequiresFeature")
object WebViewProfiles : ProfileDirectory {
    override fun supported() = WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE)

    override fun exists(name: String) = name in ProfileStore.getInstance().allProfileNames

    override fun create(name: String) {
        ProfileStore.getInstance().getOrCreateProfile(name)
    }
}

/**
 * SPEC §8.2: binds each exact app id to one persistent named Profile.
 *
 * A first registration may create the binding only when the app has no record
 * and its Profile neither exists nor has an owner. It records the loader's
 * store rule with the binding, before the Profile exists. Afterwards the
 * record, the Profile owner and the Profile itself must all agree, and the
 * record must carry the current rule (SPEC §8.4). Nothing is ever replaced,
 * repaired or deleted here: a refusal preserves every store.
 */
class PortalRegistry(
    private val store: RegistrationStore,
    private val profiles: ProfileDirectory = WebViewProfiles,
) {
    sealed interface Outcome {
        /** [created] is true only for the first registration of this app. */
        class Bound(val identity: MiniAppIdentity, val created: Boolean) : Outcome

        class Refused(val refusal: Refusal) : Outcome
    }

    fun bind(identity: MiniAppIdentity): Outcome {
        if (!profiles.supported()) return Outcome.Refused(Refusal.UNSUPPORTED)
        val expected = StoredBinding(identity.id, identity.origin, identity.profileName, PackageLoader.STORE_RULE)
        val stored = store.bindingFor(identity.id)
        val owner = store.ownerOf(identity.profileName)
        val profileExists = profiles.exists(identity.profileName)

        if (stored == null) {
            // A first registration needs a verifiably unassigned store.
            if (owner != null) return Outcome.Refused(Refusal.BINDING_CONFLICT)
            if (profileExists) return Outcome.Refused(Refusal.UNVERIFIED_STORE)
            if (!store.record(expected)) return Outcome.Refused(Refusal.NOT_RECORDED)
            profiles.create(identity.profileName)
            return Outcome.Bound(identity, created = true)
        }
        if (stored.copy(eligibility = expected.eligibility) != expected || owner != identity.id) {
            return Outcome.Refused(Refusal.BINDING_CONFLICT)
        }
        // Never recreate a store that an existing binding has lost.
        if (!profileExists) return Outcome.Refused(Refusal.STORE_MISSING)
        // A store from before the rule, or under another one, may hold a service worker.
        if (stored.eligibility != expected.eligibility) return Outcome.Refused(Refusal.STORE_INELIGIBLE)
        return Outcome.Bound(identity, created = false)
    }
}
