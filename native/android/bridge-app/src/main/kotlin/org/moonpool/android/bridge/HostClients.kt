package org.moonpool.android.bridge

import android.annotation.SuppressLint
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.webkit.ProfileStore
import java.net.Authenticator
import java.net.CookieHandler
import java.net.CookieManager
import java.net.PasswordAuthentication
import java.net.URL
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import javax.net.ssl.HttpsURLConnection
import org.json.JSONObject
import org.moonpool.android.portal.MiniAppIdentity

/**
 * C10: the host app has a client and a web view of its own for the service of its mini apps. Android keeps the
 * cookies and the password of the client for the whole process, and the web view uses the default store.
 */
internal class HostClients(private val harness: Harness, private val places: Map<String, String>) {
    private val passwords = AtomicInteger()
    private lateinit var browser: WebView

    /** Each of the two gets a cookie and sends it with its next request. */
    @SuppressLint("SetJavaScriptEnabled")
    fun signIn(): JSONObject {
        CookieHandler.setDefault(CookieManager())
        Authenticator.setDefault(object : Authenticator() {
            /** Android asks again if the password does not help. */
            override fun getPasswordAuthentication(): PasswordAuthentication? =
                if (passwords.incrementAndGet() == 1) PasswordAuthentication("host", "secret".toCharArray()) else null
        })
        val removed = CompletableFuture<Boolean>()
        harness.onUi { android.webkit.CookieManager.getInstance().removeAllCookies(removed::complete) }
        removed.get(30, TimeUnit.SECONDS)
        browser = harness.onUi {
            WebView(harness.context).apply {
                harness.attach(this)
                settings.javaScriptEnabled = true
                webViewClient = WebViewClient()
                loadUrl(url("page"))
            }
        }
        val page = poll("the host's page") {
            read("document.readyState === 'complete' ? { title: document.title, cookie: document.cookie } : null")
                ?.takeIf { (it as JSONObject).getString("title").isNotEmpty() }
        }
        return JSONObject().put("page", page).put("seed", request("seed")).put("before", request("before"))
            .put("fetchBefore", fetch("fetchBefore"))
    }

    /** They still send their own cookies. The mini apps' web views have none, and nobody has asked for the password. */
    fun signedIn(apps: List<String>): JSONObject {
        val passwordsBefore = passwords.get()
        val stores = harness.onUi {
            JSONObject(apps.associateWith { app ->
                ProfileStore.getInstance().getProfile(MiniAppIdentity.of(app).profileName)!!.cookieManager.hasCookies()
            })
        }
        return JSONObject().put("after", request("after")).put("fetchAfter", fetch("fetchAfter")).put("stores", stores)
            .put("passwordsBefore", passwordsBefore).put("challenge", request("challenge")).put("passwords", passwords.get())
    }

    private fun url(step: String) = "${places.getValue("main")}/s?case=C10-host&step=$step"

    private fun request(step: String): Int = (URL(url(step)).openConnection() as HttpsURLConnection).responseCode

    private fun fetch(step: String): Any {
        read("(fetch('${url(step)}').then((answer) => { window.$step = answer.status; }), null)")
        return poll("the answer to the host's page") { read("window.$step ?? null") }
    }

    private fun read(expression: String) = harness.evaluate(browser, "JSON.stringify($expression)")
}
