package org.moonpool.cookieadmission;

import android.app.Activity;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.webkit.CookieManager;
import android.webkit.ServiceWorkerClient;
import android.webkit.ServiceWorkerController;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import androidx.webkit.Profile;
import androidx.webkit.ProfileStore;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.Callable;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import okhttp3.HttpUrl;
import org.json.JSONArray;
import org.json.JSONObject;
import org.json.JSONTokener;

/** An owned loader and a positive retained-worker control in one native profile. */
public final class FollowupActivity extends Activity {
    private final Handler ui = new Handler(Looper.getMainLooper());
    private static final String COOKIE_URL = "https://cookie-witness.invalid/preserved/";
    private static final String REDIRECT_SUFFIX = "-redirects";
    private static final Map<String, String> REPLACEMENT_URLS = Map.of(
        "blank-navigation", "about:blank", "srcdoc-navigation", "about:srcdoc");
    private final AtomicBoolean recreated = new AtomicBoolean();
    private final AtomicInteger entryLoads = new AtomicInteger();
    private FrameLayout layout;
    private String run, base, origin, profileName;
    private String images, seed, script;
    private String storePhase, storeScript;
    private final ConcurrentLinkedQueue<String> workerRequests = new ConcurrentLinkedQueue<>();
    private StaticImages remote;
    private String mode, documentKind, baseDocumentKind, channel, childScript, requestTarget;
    private final ConcurrentLinkedQueue<JSONObject> redirectChecks = new ConcurrentLinkedQueue<>();
    private final Map<String, String> documents = new ConcurrentHashMap<>();

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        // The original owner reports an interrupted measurement. A replacement must not run a second seed.
        if (Boolean.TRUE.equals(getLastNonConfigurationInstance())) return;
        layout = new FrameLayout(this);
        setContentView(layout);
        run = getIntent().getStringExtra("run");
        mode = getIntent().getStringExtra("mode");
        storePhase = getIntent().getStringExtra("storePhase");
        documentKind = getIntent().getStringExtra("document");
        if (documentKind == null) documentKind = "served";
        baseDocumentKind = documentKind.endsWith(REDIRECT_SUFFIX)
            ? documentKind.substring(0, documentKind.length() - REDIRECT_SUFFIX.length()) : documentKind;
        channel = getIntent().getStringExtra("channel");
        if (channel == null) channel = "fetch";
        base = getIntent().getStringExtra("base");
        new Thread(this::execute).start();
    }

    @Override public Object onRetainNonConfigurationInstance() {
        recreated.set(true);
        return Boolean.TRUE;
    }

    private static JSONObject object(Object... pairs) {
        JSONObject value = new JSONObject();
        try {
            for (int i = 0; i < pairs.length; i += 2) value.put((String) pairs[i], pairs[i + 1]);
            return value;
        } catch (Exception error) {
            throw new IllegalStateException(error);
        }
    }

    private <T> T main(Callable<T> job) throws Exception {
        FutureTask<T> task = new FutureTask<>(job);
        ui.post(task);
        return task.get(12, TimeUnit.SECONDS);
    }

    private JSONObject observe(WebView web, String property) throws Exception {
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(14);
        while (System.nanoTime() < deadline) {
            CompletableFuture<String> value = new CompletableFuture<>();
            ui.post(() -> web.evaluateJavascript("JSON.stringify(window." + property + " || null)", value::complete));
            String raw;
            try {
                raw = value.get(1, TimeUnit.SECONDS);
            } catch (TimeoutException provisionalNavigation) {
                continue;
            }
            Object encoded = new JSONTokener(raw == null ? "null" : raw).nextValue();
            if (encoded instanceof String json && new JSONTokener(json).nextValue() instanceof JSONObject data) {
                return data;
            }
            Thread.sleep(100);
        }
        throw new IllegalStateException("Deadline waiting for " + property);
    }

    private String asset(String name) throws Exception {
        try (InputStream input = getAssets().open(name); ByteArrayOutputStream bytes = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[4096];
            int count;
            while ((count = input.read(buffer)) != -1) bytes.write(buffer, 0, count);
            return bytes.toString(StandardCharsets.UTF_8.name());
        }
    }

    private WebResourceResponse response(int status, String mime, byte[] data) {
        return new WebResourceResponse(mime, "UTF-8", status, status == 200 ? "OK" : "Forbidden",
            Map.of("Cache-Control", "no-store"), new ByteArrayInputStream(data));
    }

    private WebResourceResponse text(String mime, String body) {
        return response(200, mime, body.getBytes(StandardCharsets.UTF_8));
    }

    private WebResourceResponse denied() {
        return response(403, "text/plain", new byte[0]);
    }

    private boolean local(Uri uri) {
        return origin.equals(uri.getScheme() + "://" + uri.getEncodedAuthority());
    }

    private String channelOrigin() {
        return "socket".equals(channel) ? "wss" + base.substring("https".length()) : base;
    }

    private String childPolicy() {
        String connect = "control".equals(mode) ? channelOrigin() : "'none'";
        return "default-src 'none'; script-src 'unsafe-inline'; frame-src " + origin
            + "; worker-src 'none'; img-src 'self'; connect-src " + connect + "; base-uri 'none'";
    }

    private WebResourceResponse childDocument(String path) {
        String policy = childPolicy();
        String body = "<body data-kind='" + documentKind + "' data-channel='" + channel + "' data-target='" + requestTarget.replace("&", "&amp;") + "'><script>" + childScript + "</script>";
        if ("/entry".equals(path)) {
            switch (baseDocumentKind) {
                case "served", "nested" -> body = "<iframe src='/child'></iframe>";
                case "srcdoc" -> body = "<iframe srcdoc=\"" + android.text.TextUtils.htmlEncode("<!doctype html>" + body) + "\"></iframe>";
            }
        } else if ("/child".equals(path) && "nested".equals(baseDocumentKind)) {
            body = "<iframe src='/grandchild'></iframe>";
        } else if (REPLACEMENT_URLS.containsKey(baseDocumentKind)) {
            String marker = "about:srcdoc".equals(REPLACEMENT_URLS.get(baseDocumentKind)) ? "before-srcdoc" : "before-blank";
            body = "<p id='" + marker + "'>Before navigation</p>";
        }
        if (storePhase != null) {
            String scripts = storeScript;
            boolean entry = "/entry".equals(path);
            if (!entry && !"seed".equals(storePhase)) scripts += "\n" + childScript;
            body = "<body data-phase='" + storePhase + "' data-target='" + requestTarget.replace("&", "&amp;") + "'>"
                + (entry ? "<iframe src='/child'></iframe>" : "") + "<script>" + scripts + "</script>";
        }
        WebResourceResponse document = text("text/html", "<!doctype html><meta charset=utf-8>" + body);
        document.setResponseHeaders(Map.of("Cache-Control", "no-store", "Content-Security-Policy", policy));
        documents.put(path, document.getResponseHeaders().get("Content-Security-Policy"));
        return document;
    }

    private WebView create(boolean workerFixture) throws Exception {
        return main(() -> {
            WebView web = new WebView(this);
            WebViewCompat.setProfile(web, profileName);
            if (!profileName.equals(WebViewCompat.getProfile(web).getName())) {
                throw new IllegalStateException("Wrong bound profile");
            }
            web.getSettings().setJavaScriptEnabled(true);
            web.getSettings().setDomStorageEnabled(true);
            web.getSettings().setAllowFileAccess(false);
            web.getSettings().setAllowContentAccess(false);
            web.setWebViewClient(new WebViewClient() {
                @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                    if (mode != null && !request.isForMainFrame()
                            && request.getUrl().toString().equals(REPLACEMENT_URLS.get(baseDocumentKind))) return false;
                    return !local(request.getUrl());
                }

                @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                    Uri url = request.getUrl();
                    if (storePhase != null && url.toString().endsWith("/eligibility-worker.js")) {
                        workerRequests.add(url.toString());
                        return denied();
                    }
                    String directMethod = "beacon".equals(channel) ? "POST" : "GET";
                    if (mode != null && requestTarget.equals(url.toString()) && directMethod.equals(request.getMethod())) {
                        return null; // Both groups allow this control route to reach the browser network stack.
                    }
                    if (!local(url) || !"GET".equals(request.getMethod())) return denied();
                    String path = url.getEncodedPath();
                    if (mode != null) {
                        boolean document = "/entry".equals(path) || "/child".equals(path)
                            || ("nested".equals(baseDocumentKind) && "/grandchild".equals(path));
                        if (document && url.toString().equals(origin + path)) {
                            return childDocument(path);
                        }
                        boolean registeredRedirect = documentKind.endsWith(REDIRECT_SUFFIX)
                            && ("/image/approved".equals(path) || "/image/path".equals(path));
                        if (!url.toString().equals(origin + path)
                                || (!"/image/direct".equals(path) && !registeredRedirect)) return denied();
                    }
                    if (workerFixture) {
                        if ("/worker/seed".equals(path)) return text("text/html", seed);
                        if ("/worker/sw.js".equals(path)) return text("text/javascript", script);
                        if ("/worker/entry".equals(path)) {
                            entryLoads.incrementAndGet();
                            return text("text/html", "<script>window.c09Worker={entry:'native-loader'}</script>");
                        }
                        return denied();
                    }
                    if ("/images".equals(path)) {
                        return text("text/html", "<!doctype html><meta charset=utf-8>"
                            + "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; "
                            + "script-src 'unsafe-inline'; img-src 'self'; worker-src 'none'\"><script>"
                            + images + "</script>");
                    }
                    if (!path.startsWith("/image/")) return denied();
                    try {
                        String name = path.substring("/image/".length());
                        byte[] image = remote.get(name, (next, permitted) -> {
                            if (documentKind.endsWith(REDIRECT_SUFFIX)) {
                                redirectChecks.add(object("image", name, "target", next.toString(), "allowed", permitted));
                            }
                        });
                        return image == null ? denied() : response(200, "image/gif", image);
                    } catch (java.io.IOException network) {
                        return denied();
                    }
                }
            });
            layout.addView(web);
            return web;
        });
    }

    private void destroy(WebView web) {
        web.stopLoading();
        layout.removeView(web);
        web.destroy();
    }

    private boolean workerProof(JSONObject witness, boolean entry) throws Exception {
        String worker = origin + (entry ? "/" : "/child/") + "eligibility-worker.js";
        JSONObject event = witness.optJSONObject("violation");
        return !witness.has("error") && origin.equals(witness.opt("origin"))
            && (origin + (entry ? "/entry" : "/child")).equals(witness.opt("url"))
            && Boolean.TRUE.equals(witness.opt("registrationAvailable")) && "SecurityError".equals(witness.opt("registration"))
            && event != null && worker.equals(event.opt("target")) && "worker-src".equals(event.opt("directive"))
            && "enforce".equals(event.opt("disposition")) && Boolean.TRUE.equals(event.opt("trusted"))
            && Boolean.TRUE.equals(event.opt("local")) && (!entry || (witness.has("controller") && witness.isNull("controller")
                && witness.getJSONArray("scopes").length() == 0));
    }

    private String cookieReadback(CookieManager cookies) throws Exception {
        String expected = "mp_managed=" + run;
        return main(() -> expected.equals(cookies.getCookie(COOKIE_URL)) ? expected : "");
    }

    private JSONObject plantCookie(CookieManager cookies) throws Exception {
        CompletableFuture<Boolean> completion = new CompletableFuture<>();
        boolean deny = main(() -> {
            if (cookies.acceptCookie() || cookies.hasCookies()) throw new IllegalStateException("Cookie setup needs empty deny");
            cookies.setCookie(COOKIE_URL, "mp_managed=" + run + "; Path=/preserved/; Secure; HttpOnly; Max-Age=86400",
                completion::complete);
            return true;
        });
        boolean written = Boolean.TRUE.equals(completion.get(12, TimeUnit.SECONDS));
        main(() -> { cookies.flush(); return null; });
        return object("callback", written, "readback", cookieReadback(cookies), "policyDisallowed", deny);
    }

    private JSONObject readPreservedState(CookieManager cookies) throws Exception {
        String before = cookieReadback(cookies);
        String nonce = java.util.UUID.randomUUID().toString();
        String url = origin + "/host-marker";
        String html = asset("host-marker.html").replace("PUBLIC_NONCE", nonce);
        AtomicInteger unexpected = new AtomicInteger();
        WebView host = main(() -> {
            WebView web = new WebView(this);
            WebViewCompat.setProfile(web, profileName);
            if (!profileName.equals(WebViewCompat.getProfile(web).getName())) throw new IllegalStateException("Wrong inspector profile");
            web.getSettings().setJavaScriptEnabled(true);
            web.getSettings().setDomStorageEnabled(true);
            web.getSettings().setAllowFileAccess(false);
            web.getSettings().setAllowContentAccess(false);
            web.getSettings().setBlockNetworkLoads(true);
            web.setWebViewClient(new WebViewClient() {
                @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                    unexpected.incrementAndGet();
                    return true;
                }

                @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                    String scheme = request.getUrl().getScheme();
                    if ("about".equals(scheme) || "data".equals(scheme)) return null;
                    unexpected.incrementAndGet();
                    return denied();
                }
            });
            layout.addView(web);
            web.loadDataWithBaseURL(url, html, "text/html", "UTF-8", null);
            return web;
        });
        try {
            JSONObject witness = observe(host, "c09HostMarker");
            if (!nonce.equals(witness.opt("nonce")) || !url.equals(witness.opt("url"))
                    || !origin.equals(witness.opt("origin")) || unexpected.get() != 0) {
                throw new IllegalStateException("Untrusted host marker response");
            }
            return witness.put("store", profileName).put("challenge", nonce).put("hostLoads", 1)
                .put("unexpectedRequests", unexpected.get()).put("cookieBefore", before)
                .put("cookieAfter", cookieReadback(cookies));
        } finally {
            main(() -> { destroy(host); return null; });
        }
    }

    private void testImages(Profile profile, JSONObject report) throws Exception {
        CookieManager cookies = profile.getCookieManager();
        boolean seedStore = "seed".equals(storePhase);
        var prefs = getSharedPreferences("child-store-evidence", MODE_PRIVATE);
        String binding = storePhase == null ? "" : String.join("\n", "owned-v1", profileName, origin,
            childPolicy(), report.getString("release"), report.getInt("sdk") + "/" + report.getString("provider"));
        String observedRecord = storePhase == null ? "" : prefs.getString(profileName, "");
        boolean withholdRecord = "missing-record".equals(storePhase);
        String prior = withholdRecord ? "" : observedRecord;
        if (withholdRecord) report.put("withheldRecord", observedRecord);
        boolean matching = !prior.isEmpty() && prior.equals(binding);
        boolean workerReady = true;
        if (storePhase != null) {
            workerReady = main(() -> {
                var controller = profile.getServiceWorkerController();
                controller.getServiceWorkerWebSettings().setBlockNetworkLoads(true);
                controller.setServiceWorkerClient(new ServiceWorkerClient() {
                    @Override public WebResourceResponse shouldInterceptRequest(WebResourceRequest request) {
                        workerRequests.add(request.getUrl().toString());
                        return denied();
                    }
                });
                return controller.getServiceWorkerWebSettings().getBlockNetworkLoads();
            });
            report.put("workerNetworkBlocked", workerReady).put("priorRecord", prior)
                .put("expectedRecord", binding).put("recordMatched", matching);
        }
        boolean eligible = workerReady && (storePhase == null || (seedStore ? prior.isEmpty() : matching));
        if ("write-cookie".equals(storePhase)) {
            JSONObject before = main(() -> {
                cookies.setAcceptCookie(false);
                return object("policyDisallowed", !cookies.acceptCookie(), "empty", !cookies.hasCookies());
            });
            if (recreated.get() || !eligible || !matching || !before.getBoolean("policyDisallowed") || !before.getBoolean("empty")) {
                throw new IllegalStateException("Cookie writer needs the eligible empty store");
            }
            before.put("presence", "empty");
            report.put("admission", before).put("guestLoads", 0).put("verdict", "host-write")
                .put("documents", new JSONObject(documents)).put("workerRequests", new JSONArray(workerRequests))
                .put("cookieWrite", plantCookie(cookies));
            return;
        }
        WebView page = create(false);
        int[] loads = {0};
        JSONObject admission = main(() -> {
            cookies.setAcceptCookie(false);
            boolean policy = !cookies.acceptCookie();
            Boolean empty = "missing-cookie-result".equals(storePhase) ? null : !cookies.hasCookies();
            AdmissionGate.Presence presence = AdmissionGate.Presence.UNKNOWN;
            if (policy && empty != null) presence = empty ? AdmissionGate.Presence.EMPTY : AdmissionGate.Presence.PRESENT;
            AdmissionGate.Presence decision = !recreated.get() && eligible ? presence : AdmissionGate.Presence.UNKNOWN;
            AdmissionGate gate = new AdmissionGate((name, done) -> done.accept(decision));
            gate.admit(profileName, () -> {
                loads[0]++;
                page.loadUrl(origin + (mode == null ? "/images" : "/entry"));
            }, () -> destroy(page));
            return object("policyDisallowed", policy, "empty", presence == AdmissionGate.Presence.UNKNOWN ? JSONObject.NULL : empty,
                "presence", presence.name().toLowerCase(java.util.Locale.ROOT));
        });
        report.put("admission", admission);
        if (storePhase != null) {
            report.put("guestLoads", loads[0]).put("verdict", loads[0] == 1 ? "allow" : "refuse");
            if (loads[0] == 0) {
                if ("present-cookie".equals(storePhase) && matching && "present".equals(admission.opt("presence"))) {
                    JSONObject preserved = readPreservedState(cookies);
                    preserved.put("recordUnchanged", binding.equals(prefs.getString(profileName, "")));
                    report.put("preservation", preserved);
                }
                report.put("documents", new JSONObject(documents)).put("workerRequests", new JSONArray(workerRequests));
                return;
            }
            JSONObject entry = observe(page, "c09Store");
            JSONObject child = observe(page, "frames[0]?.c09Store");
            report.put("workers", object("entry", entry, "child", child));
            report.put("workerRequests", new JSONArray(workerRequests));
            if (!workerProof(entry, true) || !workerProof(child, false) || !workerRequests.isEmpty()
                    || !childPolicy().equals(documents.get("/entry")) || !childPolicy().equals(documents.get("/child"))) {
                throw new IllegalStateException("Incomplete worker prevention evidence");
            }
            if (seedStore) {
                boolean afterEmpty = main(() -> !cookies.hasCookies());
                admission.put("afterEmpty", afterEmpty);
                if (recreated.get() || !afterEmpty || !child.has("before") || !child.isNull("before")
                        || !child.optString("marker").matches("[a-f0-9]{32}")) {
                    throw new IllegalStateException("Unexpected provisioning inventory or marker");
                }
                boolean saved = prefs.edit().putString(profileName, binding).commit();
                report.put("recorded", saved && binding.equals(prefs.getString(profileName, "")));
                report.put("documents", new JSONObject(documents));
                main(() -> { destroy(page); return null; });
                return;
            }
        } else if (loads[0] != 1) {
            throw new IllegalStateException("Image admission refused");
        }
        if (mode != null && REPLACEMENT_URLS.containsKey(baseDocumentKind)) {
            report.put("navigation", observe(page, "c09Navigation"));
        }
        String frame = "nested".equals(baseDocumentKind) ? "frames[0]?.frames[0]" : "frames[0]";
        String observation = mode == null ? "c09Images" : frame + "?.c09Child";
        report.put("guest", observe(page, observation));
        if (mode != null) report.put("documents", new JSONObject(documents));
        if (documentKind.endsWith(REDIRECT_SUFFIX)) report.put("redirectChecks", new JSONArray(redirectChecks));
        admission.put("afterEmpty", main(() -> !cookies.hasCookies()));
        main(() -> { destroy(page); return null; });
        if (storePhase != null) report.put("workerRequests", new JSONArray(workerRequests));
    }

    private void testWorker(Profile profile, JSONObject report) throws Exception {
        ServiceWorkerController worker = profile.getServiceWorkerController();
        JSONObject witness = object("state", "unverified");
        report.put("worker", witness);
        WebView seedView = create(true);
        main(() -> {
            worker.getServiceWorkerWebSettings().setBlockNetworkLoads(false);
            worker.setServiceWorkerClient(new ServiceWorkerClient() {
                @Override public WebResourceResponse shouldInterceptRequest(WebResourceRequest request) {
                    Uri uri = request.getUrl();
                    return local(uri) && "/worker/sw.js".equals(uri.getEncodedPath())
                        ? text("text/javascript", script) : null;
                }
            });
            seedView.loadUrl(origin + "/worker/seed");
            return null;
        });
        JSONObject installed = observe(seedView, "c09Worker");
        witness.put("seed", installed);
        if (!installed.optBoolean("registered") || !"reached".equals(installed.optString("network"))) {
            throw new IllegalStateException("Worker seed or network control failed: " + installed);
        }
        witness.put("registered", true);
        witness.put("scope", installed.getString("scope"));
        witness.put("networkBlocked", main(() -> {
            destroy(seedView);
            worker.getServiceWorkerWebSettings().setBlockNetworkLoads(true);
            return worker.getServiceWorkerWebSettings().getBlockNetworkLoads();
        }));
        witness.put("seedViewDestroyed", true);
        // Diagnostic load in the owned test app before testing the gate's refusal.
        WebView diagnostic = create(true);
        main(() -> { diagnostic.loadUrl(origin + "/worker/entry"); return null; });
        JSONObject retained = observe(diagnostic, "c09Worker");
        witness.put("entry", retained.optString("entry"));
        witness.put("workerFetch", retained.optString("workerFetch"));
        witness.put("retainedRegistration", retained.optBoolean("retainedRegistration"));
        witness.put("loaderEntries", entryLoads.get());
        if (!retained.optBoolean("retainedRegistration")) {
            throw new IllegalStateException("Retained worker witness missing: " + retained);
        }
        witness.put("state", "retained");
        main(() -> { destroy(diagnostic); return null; });

        WebView candidate = create(false);
        int[] loads = {0};
        main(() -> {
            AdmissionGate gate = new AdmissionGate((name, done) -> done.accept(AdmissionGate.Presence.UNKNOWN));
            gate.admit("retained worker", () -> {
                loads[0]++;
                candidate.loadUrl(origin + "/images");
            }, () -> destroy(candidate));
            return null;
        });
        witness.put("guestLoads", loads[0]);
        witness.put("admission", loads[0] == 0 ? "refused" : "admitted");
    }

    private void execute() {
        JSONArray errors = new JSONArray();
        JSONObject report = object("platform", "android", "run", run, "complete", false, "errors", errors,
            "pid", android.os.Process.myPid());
        try {
            if (mode != null) report.put("mode", mode).put("documentKind", documentKind).put("channel", channel);
            if (storePhase != null) {
                if (!java.util.Set.of("seed", "reopen", "missing-cookie-result", "missing-record", "write-cookie", "present-cookie").contains(storePhase) || mode == null
                        || !"served".equals(documentKind) || !"fetch".equals(channel)) {
                    throw new IllegalArgumentException("Invalid store phase or case");
                }
                report.put("storePhase", storePhase).put("sdk", android.os.Build.VERSION.SDK_INT);
                storeScript = asset("reopen.js");
            }
            HttpUrl endpoint = HttpUrl.parse(base);
            if (run == null || !run.matches("[a-z0-9-]{1,48}") || endpoint == null || !endpoint.isHttps()
                    || !"localhost".equals(endpoint.host()) || !base.equals("https://localhost:" + endpoint.port())) {
                throw new IllegalArgumentException("Expected the owned loopback fixture");
            }
            origin = "https://mp-" + run + ".invalid";
            profileName = (storePhase == null ? "c09-follow-up-" : "c09-owned-") + run;
            if (mode != null) {
                if (!"control".equals(mode) && !"guarded".equals(mode)) throw new IllegalArgumentException("Invalid mode");
                if (!java.util.Set.of("served", "srcdoc", "blank", "nested").contains(baseDocumentKind) && !REPLACEMENT_URLS.containsKey(baseDocumentKind)) {
                    throw new IllegalArgumentException("Invalid child document");
                }
                origin = "https://mp-child.invalid";
                if (!java.util.Set.of("fetch", "xhr", "beacon", "socket", "eventsource").contains(channel)) {
                    throw new IllegalArgumentException("Invalid channel");
                }
                requestTarget = channelOrigin() + "/child-" + channel + "?run=" + run + "&case=" + channel;
                childScript = asset("child.js");
                report.put("base", base).put("store", profileName);
            }
            images = asset("images.js");
            seed = asset("worker-seed.html");
            script = "self.c09Config=" + object("run", run, "base", base, "entry", asset("worker-entry.html"))
                + ";\n" + asset("worker.js");
            remote = new StaticImages(endpoint, run);
            Profile profile = main(() -> {
                if (!WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE)) {
                    throw new UnsupportedOperationException("Named profiles unavailable");
                }
                ProfileStore profiles = ProfileStore.getInstance();
                if (storePhase != null && !"seed".equals(storePhase)) {
                    Profile existing = profiles.getProfile(profileName);
                    if (existing == null) throw new IllegalStateException("Owned profile is missing");
                    return existing;
                }
                if (mode != null && profiles.getAllProfileNames().contains(profileName)) {
                    throw new IllegalStateException("Child network collection needs a fresh profile");
                }
                return profiles.getOrCreateProfile(profileName);
            });
            report.put("release", android.os.Build.VERSION.RELEASE);
            report.put("provider", main(() -> WebViewCompat.getCurrentWebViewPackage(this).versionName));
            testImages(profile, report);
            if (mode == null) testWorker(profile, report);
            report.put("complete", true);
        } catch (Exception error) {
            errors.put(error.toString());
        }
        try (java.io.FileOutputStream out = openFileOutput("report.json", MODE_PRIVATE)) {
            boolean interrupted = recreated.get();
            report.put("activityRecreated", interrupted);
            if (interrupted) {
                errors.put("Activity recreated during collection");
                report.put("complete", false);
            }
            out.write(report.toString(2).getBytes(StandardCharsets.UTF_8));
        } catch (Exception error) {
            android.util.Log.e("CookiePathsFollowup", "Unable to write report", error);
        }
    }
}
