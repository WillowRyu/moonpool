package com.example.corner

import android.content.Context
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import java.util.concurrent.Executors
import org.json.JSONObject

/** Somebody who has signed in. [token] is the login: it goes to the shop's service and nowhere else. */
class Account(val id: String, val name: String, val email: String, val token: String)

/**
 * The app's own client of the shop's service. It shares nothing with what the Moonpool libraries use for a mini app, which
 * may ask the same service and gets no login from here.
 */
class Shop(private val app: Context) {
    private val saved = app.getSharedPreferences("login", Context.MODE_PRIVATE)
    private val requests = Executors.newSingleThreadExecutor()

    /** Null while nobody has signed in. */
    var account: Account? = saved.getString("account", null)?.let(::accountOf)
        private set

    /** [done] runs on the UI thread, like every one here, and says whether it has worked. */
    fun signIn(user: String, done: (Boolean) -> Unit) = ask("/login", body = user) { answer ->
        if (answer != null) {
            saved.edit().putString("account", answer).apply()
            account = accountOf(answer)
        }
        done(answer != null)
    }

    fun signOut() {
        account = null
        saved.edit().clear().apply()
    }

    /** The points of whoever has signed in. Says nothing if the service does not, or if somebody else is there meanwhile. */
    fun points(done: (Int) -> Unit) {
        val asking = account ?: return
        ask("/me", token = asking.token) { answer ->
            if (answer != null && asking === account) done(JSONObject(answer).getInt("points"))
        }
    }

    private fun ask(path: String, token: String? = null, body: String? = null, done: (String?) -> Unit) = requests.execute {
        val answer = try {
            val connection = URI(SERVICE + path).toURL().openConnection() as HttpURLConnection
            connection.connectTimeout = TIMEOUT_MS
            connection.readTimeout = TIMEOUT_MS
            if (token != null) connection.setRequestProperty("Authorization", "Bearer $token")
            if (body != null) {
                connection.doOutput = true
                connection.outputStream.use { it.write(body.toByteArray()) }
            }
            if (connection.responseCode == 200) connection.inputStream.use { it.readBytes().decodeToString() } else null
        } catch (unreachable: IOException) {
            null
        }
        app.mainExecutor.execute { done(answer) }
    }

    private fun accountOf(answer: String) = JSONObject(answer).run {
        Account(getString("id"), getString("name"), getString("email"), getString("token"))
    }

    companion object {
        const val SERVICE = "https://localhost:47443"
        private const val TIMEOUT_MS = 5_000
    }
}
