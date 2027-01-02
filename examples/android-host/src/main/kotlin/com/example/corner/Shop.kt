package com.example.corner

import android.content.Context
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import java.util.concurrent.Executors
import org.json.JSONException
import org.json.JSONObject

/** Somebody who has signed in, as the shop's service has [answer]ed. */
class Account(val answer: String) {
    private val parts = JSONObject(answer)

    /** It never changes, and never belongs to somebody else later. */
    val id: String = parts.getString("id").ifEmpty { throw JSONException("nobody has an empty id") }
    val name: String = parts.getString("name")
    val email: String = parts.getString("email")

    /** The login. It goes to the shop's service and nowhere else. */
    val token: String = parts.getString("token")
}

/**
 * The app's own client of the shop's service. It shares nothing with what the Moonpool libraries use for a mini app, and it
 * asks an origin that the mini app cannot ask. What it is given to call back runs on the UI thread.
 *
 * @param onLoginEnded the service does not accept the login any more.
 */
class Shop(private val app: Context, private val onLoginEnded: () -> Unit) {
    private val saved = app.getSharedPreferences("login", Context.MODE_PRIVATE)
    private val requests = Executors.newSingleThreadExecutor()

    /** Null while nobody has signed in. */
    var account: Account? = saved.getString("account", null)?.let(::Account)
        private set

    /** [done] hears whether it has worked, and nothing if somebody has signed in meanwhile. */
    fun signIn(user: String, done: (Boolean) -> Unit) = ask("/login", body = user, read = ::Account) { _, found ->
        if (account != null) return@ask
        if (found != null) {
            saved.edit().putString("account", found.answer).apply()
            account = found
        }
        done(found != null)
    }

    fun signOut() {
        account = null
        saved.edit().clear().apply()
    }

    /** The points of whoever has signed in. Says nothing if the service does not, or if somebody else is there meanwhile. */
    fun points(done: (Int) -> Unit) {
        val asking = account ?: return
        ask("/me", token = asking.token, read = { JSONObject(it).getInt("points") }) { status, points ->
            when {
                asking !== account -> Unit
                status == HttpURLConnection.HTTP_UNAUTHORIZED -> onLoginEnded()
                points != null -> done(points)
            }
        }
    }

    /** [done] gets the status, which is 0 without an answer, and what [read] makes of a good one. */
    private fun <T> ask(path: String, token: String? = null, body: String? = null, read: (String) -> T, done: (Int, T?) -> Unit) =
        requests.execute {
            var status = 0
            val found = try {
                val connection = URI(SERVICE + path).toURL().openConnection() as HttpURLConnection
                connection.connectTimeout = TIMEOUT_MS
                connection.readTimeout = TIMEOUT_MS
                if (token != null) connection.setRequestProperty("Authorization", "Bearer $token")
                if (body != null) {
                    connection.doOutput = true
                    connection.outputStream.use { it.write(body.toByteArray()) }
                }
                status = connection.responseCode
                if (status == 200) read(connection.inputStream.use { it.readBytes().decodeToString() }) else null
            } catch (unreachable: IOException) {
                null
            } catch (somethingElse: JSONException) {
                null
            }
            app.mainExecutor.execute { done(status, found) }
        }

    private companion object {
        const val SERVICE = "https://localhost:47443"
        const val TIMEOUT_MS = 5_000
    }
}
