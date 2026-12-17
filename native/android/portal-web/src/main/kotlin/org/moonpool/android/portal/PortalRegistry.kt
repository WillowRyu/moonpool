package org.moonpool.android.portal

import android.annotation.SuppressLint
import android.content.Context
import androidx.webkit.ProfileStore
import androidx.webkit.WebViewFeature
import org.json.JSONException
import org.json.JSONObject

/** Why a Portal was not opened. Every refusal leaves existing data in place. */
enum class Refusal {
    INVALID_ID,
    INVALID_PACKAGE_ROOT,
    MANIFEST_UNREADABLE,
    MANIFEST_INVALID,
    MANIFEST_MISMATCH,
    ENTRY_UNREPRESENTABLE,
    UNSUPPORTED,
    UNVERIFIED_STORE,
    STORE_MISSING,
    BINDING_CONFLICT,
    NOT_RECORDED,
    PROFILE_NOT_APPLIED,
}

/** The persisted assignment of one exact app id to its origin and Profile. */
data class StoredBinding(val id: String, val origin: String, val profileName: String)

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
            StoredBinding(id, json.getString("origin"), json.getString("profile"))
        } catch (corrupt: JSONException) {
            // An unreadable record is still a record: it conflicts, it is not absent.
            StoredBinding(id, "", "")
        }
    }

    override fun ownerOf(profileName: String): String? = preferences.getString("profile/$profileName", null)

    override fun record(binding: StoredBinding): Boolean {
        val json = JSONObject().put("origin", binding.origin).put("profile", binding.profileName)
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
 * and its Profile neither exists nor has an owner. Afterwards the record, the
 * Profile owner and the Profile itself must all agree. Nothing is ever
 * replaced, repaired or deleted here: a refusal preserves every store.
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
        val expected = StoredBinding(identity.id, identity.origin, identity.profileName)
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
        if (stored != expected || owner != identity.id) return Outcome.Refused(Refusal.BINDING_CONFLICT)
        // Never recreate a store that an existing binding has lost.
        if (!profileExists) return Outcome.Refused(Refusal.STORE_MISSING)
        return Outcome.Bound(identity, created = false)
    }
}
