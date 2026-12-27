package org.moonpool.android.bridge

import java.io.File
import java.net.URL
import javax.net.ssl.HttpsURLConnection
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.guest.BridgedPortals
import org.moonpool.android.host.MoonpoolHostEngine
import org.moonpool.android.http.NativeSessions
import org.moonpool.android.http.PublicSuffixList
import org.moonpool.android.portal.Inspection
import org.moonpool.android.portal.RemoteImage
import org.moonpool.android.portal.RemoteImageRegistration

/**
 * T42: mini apps in real pages reach a service through the native client, with the cookies of their app. The service
 * is t42_fixture.py on the development machine.
 *
 * @param places the origins of this run, by their names in the case file
 */
internal class ServiceScenarios(
    harness: Harness,
    engine: MoonpoolHostEngine,
    hook: String,
    private val places: Map<String, String>,
) : PortalScenarios(harness, engine, hook), ServiceBench {
    private val file = asset("t42-services.json")
    private val host = HostClients(harness, places)
    private val open = HashMap<String, Opened>()

    private val publicSuffixes = lazy { PublicSuffixList.of(context.assets.open(PublicSuffixList.ASSET).use { it.readBytes() }) }

    /** Where the Portals whose first reset fails keep their cookies. */
    private val failing = File(context.cacheDir, "failing").apply {
        setWritable(true)
        deleteRecursively()
    }
    private var resets = 0
    private val otherPortals = mapOf(
        "none" to BridgedPortals(context, engine, web, storage = null, service = { null }),
        "clear fails" to BridgedPortals(context, engine, web(NativeSessions(publicSuffixes, failing)), storage = null),
    )

    /** C10: the host app signs in to the same service in its own ways, and still is when all the others are done. */
    fun hostBefore() = host.signIn()

    fun hostAfter() = host.signedIn(listOf(A, B, SHOP))

    /** C04: the cases of the cookie profile, on the library's jar alone. */
    fun cookies() = CookieReplay.run(publicSuffixes, asset("t42-cookies.json").getJSONArray("cases"))

    /** C05: which services can be registered. */
    fun registrations(): JSONArray {
        val tried = file.getJSONArray("registrations")
        return JSONArray(List(tried.length()) {
            val services = tried.getJSONObject(it).getJSONArray("services").strings().map(places::fill)
            val inspection = harness.onUi { web.inspect(context, registration(A, services = services)) }
            (inspection as? Inspection.Refused)?.refusal?.name ?: JSONObject.NULL
        })
    }

    /** C01-C08, C11: the shared cases. */
    fun cases() = ServiceCases(file, places, this).run()

    override fun open(name: String, described: JSONObject) {
        val app = registration(described.getString("app"), services = described.getJSONArray("services").strings())
        val granting = granting(described.getJSONArray("scopes").strings())
        val portal = open(ready(app, granting, portals = otherPortals[described.optString("sessions")] ?: portals(null)))
        portal.page.awaitDocument().run(INITIALIZE)
        open[name] = portal
    }

    override fun close(name: String) = open.remove(name)!!.close()

    override fun reload(name: String) {
        open.getValue(name).page.leave("location.reload()").run(INITIALIZE)
    }

    override fun call(name: String, method: String, params: JSONObject): () -> JSONObject? {
        val page = open.getValue(name).page
        // Nothing in the directory can be deleted during the first reset. That has to be enough.
        if (name == "A clear fails") failing.setWritable(method != "http.resetSession" || resets++ > 0)
        // A long text is reported by its length and digest.
        val call = page.start(
            """
            $CLIENT
            const outcome = await attempt('$method', ${asciiJson(params.toString())});
            const text = outcome.value?.bodyText ?? '';
            if (text.length <= 1000) return outcome;
            const bodyText = { length: text.length, sha256: await __t40.digest(text) };
            return { value: { ...outcome.value, bodyText } };
            """,
        )
        return { page.outcome(call)?.getJSONObject("value") }
    }

    override fun control(path: String) {
        val connection = URL(places.getValue("control") + path).openConnection() as HttpsURLConnection
        check(connection.responseCode == 200) { "$path answers ${connection.responseCode}" }
    }

    /** C09, C12: an ordinary app in the web view that a host would give it. */
    fun shop(): JSONObject {
        val main = places.getValue("main")
        val picture = RemoteImage("picture.gif", "$main/picture.gif?case=C12-shop&step=picture", "image/gif")
        val app = registration(SHOP, RemoteImageRegistration(listOf(picture)), listOf(main))
        val portal = open(ready(app, granting(listOf("http", "cookies"))), hooked = false)
        val read = { expression: String -> harness.evaluate(portal.webView, "JSON.stringify($expression)") }
        poll("the script of the shop") { read("window.startShop ? (startShop('$main'), true) : null") }
        return poll("the result of the shop") { read("window.t42page ?? null") as? JSONObject }.also { portal.close() }
    }

    private companion object {
        const val A = "com.example.service.a"
        const val B = "com.example.service.b"
        const val SHOP = "com.example.service.shop"
        const val INITIALIZE = "$CLIENT return client.initialize();"
    }
}
