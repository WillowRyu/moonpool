package org.moonpool.android.bridge

import android.annotation.SuppressLint
import android.webkit.WebView
import androidx.webkit.WebViewCompat
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import org.json.JSONObject
import org.moonpool.android.guest.BridgedPortals
import org.moonpool.android.guest.ColorScheme
import org.moonpool.android.guest.HostConfiguration
import org.moonpool.android.guest.Preparation
import org.moonpool.android.host.MoonpoolHostEngine
import org.moonpool.android.http.NativeSessions
import org.moonpool.android.portal.HostAccount
import org.moonpool.android.portal.PortalOpening
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.SharedPreferencesRegistrationStore

/** E15: the first mini app of a process, from the wish of the user to the first answer of the host that its page has. */
@SuppressLint("RequiresFeature") // The report's feature section requires all of them.
internal class StartScenario(private val harness: Harness, private val connect: () -> MoonpoolHostEngine) {
    private val context = harness.context

    /** In milliseconds. A [warm] host app has got ready while the user was still looking at something else. */
    fun start(warm: Boolean): JSONObject {
        val ready = if (warm) {
            harness.onUi { PortalWeb.warmUp(context) }
            connect().also { Thread.sleep(2_000) }
        } else {
            null
        }
        val began = System.currentTimeMillis()
        val start = System.nanoTime()
        val web = PortalWeb(PortalRegistry(SharedPreferencesRegistrationStore(context), NativeSessions.shared(context)))
        val portals = BridgedPortals(context, ready ?: connect(), web, storage = null)
        val preparation = CompletableFuture<Preparation>()
        harness.onUi {
            val host = HostConfiguration("Moonpool bridge", "0.4.0", emptyList(), "ko-KR", ColorScheme.LIGHT)
            portals.prepare(registration("com.example.limits"), HostAccount.NONE, host) { preparation.complete(it) }
        }
        val portal = (preparation.get(30, TimeUnit.SECONDS) as Preparation.Ready).portal
        val webView = harness.onUi {
            WebView(context).also { view ->
                harness.attach(view)
                val opening = portal.open(view) { loader ->
                    WebViewCompat.addDocumentStartJavaScript(view, ASK, setOf(loader.identity.origin))
                    LocalClient(loader)
                }
                check(opening is PortalOpening.Opened) { "refused: ${(opening as PortalOpening.Refused).refusal}" }
            }
        }
        val opened = (System.nanoTime() - start) / 1e6
        val answered = poll("the first answer") { harness.evaluate(webView, "JSON.stringify(window.answered ?? null)") as? Number }
        harness.onUi { portal.close() }
        return JSONObject().put("opened", opened).put("answered", answered.toDouble() - began)
    }

    private companion object {
        /** Page code: when the page has the first answer, by the clock that the device shows. */
        const val ASK = """
            addEventListener('DOMContentLoaded', async () => {
              await (await window.moonpool.connect()).initialize();
              window.answered = performance.timeOrigin + performance.now();
            });
        """
    }
}
