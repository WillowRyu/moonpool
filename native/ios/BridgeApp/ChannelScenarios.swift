import Foundation
import MoonpoolGuestBridge
import MoonpoolHostRuntime
import MoonpoolPortalWeb
import WebKit

private let appA = "com.example.bridge.a"
private let appB = "com.example.bridge.b"
private let appP = "com.example.bridge.p"

/// The channel with a `RecordingHost` behind it, in real Portals and WebViews. Only
/// here can a scenario repeat a real message with one detail changed, decide when
/// host text exists, or leave a call without an answer.
@MainActor
final class ChannelScenarios {
    /// One Portal with a real channel and a recording host.
    @MainActor
    final class Recorded {
        let host: RecordingHost
        let channel: GuestChannel
        let relay: Relay?
        let handler: WatchingHandler
        let portal: Portal
        let page: Page

        /// Nil where the library's own guard is in place.
        var unguarded: Unguarded?

        init(_ host: RecordingHost, _ channel: GuestChannel, _ relay: Relay?, _ handler: WatchingHandler, _ portal: Portal) {
            self.host = host
            self.channel = channel
            self.relay = relay
            self.handler = handler
            self.portal = portal
            page = Page(portal)
        }

        /// Hands the channel one message and tells what became of it. `answers` hears later answers too.
        func offer(_ message: GuestMessage, _ answers: Answers = Answers()) -> Section {
            let counts = channel.counts, texts = host.texts.count, calls = host.calls.count
            channel.receive(message) { value, refusal in answers.values.append(refusal ?? value ?? "nothing") }
            return [
                "counted": channel.counts.filter { $0.value != counts[$0.key, default: 0] }.map(\.key.rawValue),
                "answers": answers.values,
                "texts": host.texts[texts...].map { "\($0.text) from \($0.from)" },
                "calls": Array(host.calls[calls...]),
            ]
        }

        func close() {
            portal.close()
            portal.removeFromSuperview()
        }
    }

    private let stage: StageController
    private let scripts: GuestScripts
    private var endings: [Section] = []
    private var portals: [(name: String, recorded: Recorded)] = []
    private lazy var web = PortalWeb(onRetire: { [unowned self] portal, refusal in
        let name = portals.first { $0.recorded.portal === portal }?.name ?? "?"
        endings.append(["told": name, "refusal": "\(refusal)", "portals": states()])
    })

    init(stage: StageController, scripts: GuestScripts) {
        self.stage = stage
        self.scripts = scripts
    }

    /// Opens `app` and waits for its first document. `wrap` may stand around the bridge.
    /// WebKit calls the channel directly unless the Portal is `relayed`. Only an `unguarded`
    /// page can leave its package.
    private func open(
        _ app: String, relayed: Bool = false, unguarded: Bool = false, wrap: (any PortalBridge) -> any PortalBridge = { $0 }
    ) async throws -> Recorded {
        let host = RecordingHost()
        let channel = GuestChannel(host: host, scripts: scripts)
        let relay = relayed ? Relay(channel) : nil
        var handler: WatchingHandler!
        let reservation = try web.reserve(registration(app), for: .noAccounts)
        defer { reservation.close() }
        let portal = try await web.open(web.inspect(registration(app)), with: reservation, bridge: wrap(relay ?? channel)) { loader in
            handler = hooked(loader)
            return handler
        }
        stage.add(portal)
        let recorded = Recorded(host, channel, relay, handler, portal)
        try await recorded.page.next()
        if unguarded { recorded.unguarded = Unguarded(portal, relay ?? channel) }
        return recorded
    }

    private func states() -> Section {
        Dictionary(uniqueKeysWithValues: portals.map { name, recorded in
            (name, ["active": recorded.portal.isActive, "webView": !recorded.portal.subviews.isEmpty])
        })
    }

    /// IG03: documents that are not the app's own package have no API, and what they send is dropped.
    func strangers() async throws -> Section {
        let look = """
            const line = document.createElement('i'), answers = [];
            let relay = false;
            line.addEventListener('moonpool:connected', () => { relay = true; });
            line.addEventListener('moonpool:answer', ({ detail }) => answers.push(detail));
            dispatchEvent(new MouseEvent('moonpool:line', { relatedTarget: line }));
            for (const [detail, data] of [[1, '\(Relay.started)'], [2, 'a text']]) line.dispatchEvent(new InputEvent('moonpool:post', { detail, data }));
            const handler = typeof window.webkit?.messageHandlers?.moonpool;
            const seen = { url: location.href, origin: self.origin, handler, relay, api: typeof window.moonpool };
            """
        var result: Section = [:]
        // The bridge is installed; nothing has been loaded yet.
        let portal = try await open(appA, unguarded: true) { bridge in
            Observed(bridge, onInstall: { webView in
                webView.callAsyncJavaScript("\(look) return seen;", in: nil, in: .page) { outcome in
                    result["initial"] = (try? outcome.get()) ?? "no answer"
                }
            })
        }
        result["countsAfterInitial"] = portal.channel.report
        portal.page.webView.loadHTMLString("<!doctype html><title>Elsewhere</title>", baseURL: URL(string: "https://other.example/")!)
        try await portal.page.next()
        result["foreign"] = try await portal.page.run(
            "\(look) while (relay && answers.length < 2) await new Promise((resolve) => setTimeout(resolve, 5)); return { ...seen, answers }"
        )["value"]
        result["past the relay"] = try await sentPastTheRelay("a text", in: portal.page)
        portal.channel.send("to nobody", to: "1")
        result["generation"] = portal.channel.generation ?? "none"
        portal.page.webView.load(URLRequest(url: portal.portal.entryURL))
        result["back"] = try await portal.page.next().describe()
        result["calls"] = portal.host.calls
        result["counts"] = portal.channel.report
        portal.close()
        return result
    }

    /// IG05: exact text and order in both directions. A Swift string has no unpaired
    /// surrogates, so the host sends every Unicode scalar instead of every code unit.
    func exact() async throws -> Section {
        let portal = try await open(appA)
        let sent = try await portal.page.run(
            "const answers = __t41.samples().map((text) => __t41.send(text)); return (await Promise.all(answers)).map(String)"
        )
        let texts = portal.host.texts.map(\.text)
        guard texts.count > 3 else { throw ScenarioFailure(detail: "only \(texts.count) texts from the page") }
        let few = texts[..<3].map(digest) + [digest(texts[3...].map { $0 as String }.joined(separator: "\n") as NSString)]
        let fromPage: Section = [
            "count": texts.count, "digests": few, "answers": Set(sent["value"] as? [String] ?? []).sorted(),
            "from": Set(portal.host.texts.map(\.from)).sorted(),
        ]

        let scalars = (0...0x10FFFF).compactMap(Unicode.Scalar.init).map(String.init)
        let samples = [scalars.joined(), scalars.joined(separator: "x"), String(repeating: "0123456789abcdef", count: 1 << 18)]
            + (0..<1000).map { "message \($0)" }
        for sample in samples { portal.channel.send(sample, to: "1") }
        let fromHost = try await portal.page.run("""
            const { log } = __t41.sessions[0];
            while (log.length < \(samples.count)) await new Promise((resolve) => setTimeout(resolve, 10));
            const [a, b, c, ...rest] = log;
            return { count: log.length, digests: await Promise.all([a, b, c, rest.join('\\n')].map(__t41.digest)) };
            """)
        portal.close()
        return ["fromPage": fromPage, "fromHost": fromHost["value"] ?? NSNull()]
    }

    private func digest(_ text: NSString) -> String {
        var units = [unichar](repeating: 0, count: text.length)
        text.getCharacters(&units, range: NSRange(location: 0, length: text.length))
        return sha256(units: units)
    }

    /// IG06: a real message with one detail changed, as a text, as a request for host text and as a start.
    func sender() async throws -> Section {
        var result: Section = [:]
        let portal = try await open(appA, relayed: true)
        let other = try await open(appB, relayed: true), twin = try await open(appA, relayed: true)
        // What the page sends that is no text does not leave the page (ADR 0058).
        result["fromPage"] = try await portal.page.run("""
            const kinds = { number: 1, truth: true, nothing: null, list: ['text'], object: { text: 'text' }, bytes: new Uint8Array(4) };
            const answers = {};
            for (const [kind, body] of Object.entries(kinds)) __t41.attempt(body).then((answer) => { answers[kind] = answer; });
            await __t41.send('probe');
            return answers;
            """)["value"]
        result["countsFromPage"] = portal.channel.report
        let keys = [portal, other, twin].compactMap { $0.relay?.keys.first?.key }
        guard keys.count == 3, let start = portal.relay?.received.first, let text = portal.relay?.received.last else {
            throw ScenarioFailure(detail: "no messages")
        }
        let key = keys[0]
        var request = text
        request.body = key

        let host = portal.portal.identity.id
        let changes: [(String, (inout GuestMessage) -> Void)] = [
            ("other WebView", { $0.webView = other.page.webView }), ("no WebView", { $0.webView = nil }),
            ("scheme https", { $0.scheme = "https" }), ("scheme upper", { $0.scheme = "MOONPOOL" }), ("scheme none", { $0.scheme = "" }),
            ("host other", { $0.host = other.portal.identity.id }), ("host sub", { $0.host = "sub.\(host)" }),
            ("host parent", { $0.host = "com.example.bridge" }), ("host dot", { $0.host = "\(host)." }),
            ("host upper", { $0.host = host.uppercased() }), ("host none", { $0.host = "" }),
            ("port", { $0.port = 8443 }), ("frame", { $0.isMainFrame = false }),
            ("number", { $0.body = 1 as NSNumber }), ("null", { $0.body = NSNull() }),
            ("list", { $0.body = [$0.body] }), ("object", { $0.body = ["text": $0.body] }),
        ]
        func offers(_ message: GuestMessage) -> Section {
            Dictionary(uniqueKeysWithValues: changes.map { name, change in
                var changed = message
                change(&changed)
                return (name, portal.offer(changed))
            })
        }
        func with(_ body: String) -> GuestMessage {
            var message = text
            message.body = body
            return message
        }
        result["text"] = offers(text).merging(["unchanged": portal.offer(text)]) { $1 }
        // An accepted request replaces the page's own, so it comes last.
        result["request"] = offers(request).merging(["unchanged": portal.offer(request)]) { $1 }
        result["strangers"] = [
            "text": portal.offer(with("\(keys[1])probe")), "request": portal.offer(with(keys[1])),
            "text of the twin": portal.offer(with("\(keys[2])probe")), "request of the twin": portal.offer(with(keys[2])),
            "no key": portal.offer(with("probe")), "part of the key": portal.offer(with(String(key.dropLast()))),
        ]
        // SPEC §4.8.1. The library's script in the page lets no such text out.
        result["lengths"] = [0, 1].map { more in
            portal.offer(with(key + String(repeating: "x", count: PortalHostRuntime.longestGuestText + more))).filter { $0.key != "texts" }
        }
        func offerEach() -> Section { ["text": portal.offer(text), "request": portal.offer(request), "start": portal.offer(start)] }
        // WebKit has reported no other document, so nobody knows which one says this.
        let open = Answers()
        _ = portal.offer(request, open)
        result["unexpected"] = ["start": portal.offer(start), "then": offerEach(), "open request": open.values]
        // Now it has reported one. A refused message changes nothing about that.
        portal.channel.documentDidCommit(.served)
        var starts = offers(start)
        starts["unchanged"] = portal.offer(start)
        result["start"] = starts
        result["replaced"] = ["text": portal.offer(text), "request": portal.offer(request)]
        let next = ((starts["unchanged"] as? Section)?["answers"] as? [[String]])?.first?.last ?? "no key"
        result["admitted"] = portal.offer(with("\(next)probe"))
        // SPEC §9.2: only a document that the loader has served.
        var documents: Section = [:]
        for (name, document) in [("failure", MainDocument.failure), ("made", .made)] {
            portal.channel.documentDidCommit(document)
            documents[name] = portal.offer(start)
        }
        result["documents"] = documents
        portal.channel.documentDidCommit(.served)
        result["again"] = portal.offer(start)
        portal.close()
        result["ended"] = offerEach()
        for (name, bystander) in [("other", other), ("twin", twin)] {
            result[name] = ["calls": bystander.host.calls, "texts": bystander.host.texts.count, "counts": bystander.channel.report]
            bystander.close()
        }
        return result
    }

    /// IG07: the page looks for a way to the host in every frame that it can reach.
    func frames() async throws -> Section {
        let portal = try await open(appA, relayed: true)
        let frames = try await portal.page.run("""
            const told = new Promise((resolve) => addEventListener('message', ({ data }) => resolve(data), { once: true }));
            const kinds = {
              initial: {}, child: { src: 'child.html' }, srcdoc: { srcdoc: '<p>srcdoc</p>' },
              blank: { src: 'child.html' }, sandboxed: { src: 'child.html', sandbox: 'allow-scripts' },
            };
            const result = {};
            for (const [kind, attributes] of Object.entries(kinds)) {
              const frame = Object.assign(document.createElement('iframe'), attributes);
              const load = () => new Promise((resolve) => { frame.onload = resolve; });
              const loaded = load();
              document.body.append(frame);
              if (kind === 'sandboxed') { result[kind] = await told; continue; }
              // The initial empty document is used at once.
              if (kind !== 'initial') await loaded;
              if (kind === 'blank') { frame.src = 'about:blank'; await load(); }
              const inner = frame.contentWindow;
              const line = inner.document.createElement('i');
              let relay = false;
              line.addEventListener('moonpool:connected', () => { relay = true; });
              inner.dispatchEvent(new inner.MouseEvent('moonpool:line', { relatedTarget: line }));
              const handler = typeof inner.webkit?.messageHandlers?.moonpool;
              result[kind] = { url: inner.location.href, handler, relay, api: typeof inner.moonpool };
            }
            await __t41.send('from the main frame');
            return result;
            """)
        portal.channel.send("to the main frame", to: "1")
        // The library speaks for no frame. So a script of this test does, in the library's world, and WebKit says where it is.
        let webView = portal.page.webView
        let send = """
            Promise.all(bodies.map((body) => webkit.messageHandlers.moonpool.postMessage(body).then((value) => value ?? 'taken', String)))
            """
        let key = portal.relay!.keys.keys.first!
        let bodies = String(decoding: try JSONSerialization.data(withJSONObject: ["\(key)text", key, Relay.started, ["text"]]), as: UTF8.self)
        webView.configuration.userContentController.addUserScript(WKUserScript(source: """
            if (window !== top) {
              const bodies = \(bodies);
              \(send).then((answers) => { document.body.dataset.answers = JSON.stringify(answers); });
            }
            """, injectionTime: .atDocumentEnd, forMainFrameOnly: false, in: .portal))
        let spoken = try await portal.page.run("""
            const frame = Object.assign(document.createElement('iframe'), { src: 'child.html' });
            document.body.append(frame);
            for (;;) {
              const answers = frame.contentDocument?.body?.dataset.answers;
              if (answers) return JSON.parse(answers);
              await new Promise((next) => { setTimeout(next, 10); });
            }
            """)
        let value = try await webView.callAsyncJavaScript(
            "return JSON.stringify(await \(send))", arguments: ["bodies": [["text"]]], contentWorld: .portal
        ) as! String
        let result: Section = [
            "spoken": spoken, "value": value,
            "frames": frames["value"] ?? NSNull(), "log": try await portal.page.log(1), "page": try await portal.page.describe(),
            "texts": portal.host.texts.map { $0.text as String }, "calls": portal.host.calls, "counts": portal.channel.report,
        ]
        portal.close()
        return result
    }

    /// The relay keeps what a document without an admission says after its start text, so here a script of the test sends it.
    private func sentPastTheRelay(_ text: String, in page: Page) async throws -> Any {
        try await page.webView.callAsyncJavaScript(
            "return webkit.messageHandlers.moonpool.postMessage(text).then(() => 'taken', String)", arguments: ["text": text], contentWorld: .portal
        ) ?? "none"
    }

    /// IG09: main documents that the loader did not serve.
    func unpackaged() async throws -> Section {
        var result: Section = [:]
        let portal = try await open(appA, unguarded: true)
        let page = portal.page, entry = portal.portal.entryURL
        let toEntry = "location.href = '\(entry.absoluteString)'"
        for (url, code) in [("blob:", toBlob), ("about:blank", "location.href = 'about:blank'")] {
            try await page.leave(code)
            var seen = try await page.describe()
            // Whatever this document says reaches nobody, also while WebKit names the next one.
            func say() async throws -> Any {
                let answers = try await page.run("return [await __t41.attempt('\(Relay.started)'), await __t41.attempt('from \(url)')]")
                return [answers["value"] ?? "none", try await sentPastTheRelay("from \(url)", in: page)]
            }
            seen["answers"] = try await say()
            portal.handler.holdsNext = true
            try await page.begin(toEntry)
            _ = try await wait(for: "the next document's request") { portal.handler.isHolding ? true : nil }
            seen["whileLoading"] = ["url": page.webView.url?.absoluteString ?? "none", "answers": try await say()]
            seen["generation"] = portal.channel.generation ?? "none"
            seen["calls"] = portal.host.calls
            portal.handler.release()
            try await page.next()
            seen["next"] = try await page.describe()
            result[url] = seen
        }
        try await page.leave(toMade)
        _ = try await page.read("(window.connecting = 'pending', window.moonpool.connect().then(() => { window.connecting = 'connected' }), null)")
        try await settle()
        var made = try await page.describe()
        made["title"] = try await page.read("document.title")
        made["connecting"] = try await page.read("window.connecting")
        made["generation"] = portal.channel.generation ?? "none"
        made["calls"] = portal.host.calls
        try await page.leave(toEntry)
        made["next"] = try await page.describe()
        result["javascript:"] = made
        result["calls"] = portal.host.calls
        result["texts"] = portal.host.texts.count
        result["counts"] = portal.channel.report
        portal.close()
        return result
    }

    /// IG10: host text for a document that has been replaced, and text that it had not asked for yet.
    func late() async throws -> Section {
        let portal = try await open(appA)
        portal.channel.send("in time", to: "1")
        // The page takes this one and asks again.
        _ = try await wait(for: "the next request") { portal.channel.counts[.asked] == 2 ? true : nil }
        portal.channel.send("with the request", to: "1")
        portal.channel.send("not asked for", to: "1")
        portal.channel.documentDidCommit(.served)
        portal.channel.send("late", to: "1")
        let result: Section = [
            "log": try await portal.page.log(2), "page": try await portal.page.refused(), "calls": portal.host.calls, "counts": portal.channel.report,
        ]
        portal.close()
        return result
    }

    /// IG14: a document that starts after the host side has ended, before the Portal ends with it.
    func hostEnded() async throws -> Section {
        let portal = try await open(appA)
        portal.host.hasEnded = true
        try await portal.page.leave("location.reload()")
        try await settle()
        let result: Section = [
            "page": try await portal.page.describe(), "generation": portal.channel.generation ?? "none",
            "calls": portal.host.calls, "counts": portal.channel.report,
        ]
        portal.close()
        return result
    }

    /// IG12: a bridge that ends while its document lives on: once while the document only waits for
    /// host text, and once right after it was sent one. The host never answers its call.
    func closed() async throws -> Section {
        ["waiting": try await closed(after: nil), "in time": try await closed(after: "in time")]
    }

    private func closed(after last: String?) async throws -> Section {
        let ping = "return (await window.moonpool.connect()).call('portal.ping')"
        let portal = try await open(appA)
        let pending = try await portal.page.start(ping)
        _ = try await wait(for: "the pending call") { portal.host.texts.isEmpty ? nil : true }
        _ = try await wait(for: "the open request") { portal.channel.counts[.asked] }
        try await settle()
        var result: Section = ["before": try await portal.page.outcome(pending) ?? "pending"]
        if let last { portal.channel.send(last, to: "1") }
        portal.channel.retire()
        portal.channel.send("after the end", to: "1")
        result["pending"] = try await wait(for: "the end of the pending call") { try await portal.page.outcome(pending) }
        result["later"] = try await portal.page.run(ping)
        result["posted"] = try await portal.page.run("return __t41.attempt('after the end')")["value"]
        result["log"] = try await portal.page.log(last == nil ? 0 : 1)
        result["page"] = try await portal.page.describe()
        // The test script has gone with the library's, so the old window marks itself.
        _ = try await portal.page.read("(window.old = true, setTimeout(() => { location.reload() }), null)")
        result["next"] = try await wait(for: "the document after the end") {
            let seen = try? await portal.page.read("""
                { old: window.old ?? false, state: document.readyState, url: location.href, api: typeof window.moonpool,
                  handler: typeof window.webkit?.messageHandlers?.moonpool, hook: typeof window.__t41 }
                """) as? [String: Any]
            return seen.flatMap { $0["old"] as? Bool == false && $0["state"] as? String == "complete" ? $0 : nil }
        }
        result["texts"] = portal.host.texts.count
        result["calls"] = portal.host.calls
        result["counts"] = portal.channel.report
        portal.close()
        return result
    }

    /// IG13: the order in which Portals end, by request and by a store refusal.
    func ending() async throws -> Section {
        func open(_ name: String, _ app: String) async throws -> Recorded {
            let recorded = try await self.open(app) { bridge in
                Observed(bridge, onRetire: { [unowned self] in endings.append(["bridge": name, "portals": states()]) })
            }
            portals.append((name, recorded))
            return recorded
        }
        let alone = try await open("alone", appA)
        alone.close()
        var result: Section = ["alone": states(), "calls": alone.host.calls]
        _ = try await open("first", appP)
        _ = try await open("second", appP)
        let bystander = try await open("bystander", appB)
        await breakPolicy(appP)
        do {
            try await self.open(appP).close()
            result["refused"] = "opened"
        } catch {
            result["refused"] = "\(error)"
        }
        result["afterRefusal"] = states()
        _ = try await bystander.page.run("return __t41.send('still here')")
        result["bystander"] = bystander.host.texts.map { $0.text as String }
        bystander.close()
        result["endings"] = endings
        // The hosts' lists would otherwise keep the ended Portals.
        for (_, recorded) in portals { recorded.portal.removeFromSuperview() }
        portals = []
        return result
    }

    /// IG16: a document that the page cache gives back, with a call that its host never answered.
    func restored() async throws -> Section {
        let portal = try await open(appA)
        let ready = try await portal.page.run("""
            const before = window.moonpool.connect();
            const old = await before;
            const seen = (window.seen = { pending: 'pending' });
            old.call('portal.ping').then(() => { seen.pending = 'answered'; }, (error) => { seen.pending = error.code; });
            document.addEventListener('visibilitychange', () => {
              seen[document.visibilityState] = { same: window.moonpool.connect() === before };
            });
            addEventListener('pageshow', ({ persisted }) => {
              const now = window.moonpool.connect();
              seen.pageshow = { persisted, same: now === before };
              old.call('portal.ping').catch((error) => { seen.old = error.code; });
              now.then((next) => { seen.next = { same: next === old }; next.call('portal.ping'); });
            }, { capture: true });
            return 'ready';
            """)
        try await portal.page.leave("document.getElementById('link').click()")
        let between = try await portal.page.describe()
        // Host text for the first document while the page cache holds it.
        portal.channel.send("while away", to: "1")
        try await portal.page.leave("history.back()")
        _ = try await wait(for: "the new client's call") { portal.host.texts.count == 2 ? true : nil }
        portal.channel.send("for the third", to: "3")
        let result: Section = [
            "ready": ready, "between": between, "log": try await portal.page.log(1), "page": try await portal.page.describe(),
            "seen": try await portal.page.read("window.seen"), "calls": portal.host.calls, "counts": portal.channel.report,
            "texts": portal.host.texts.map { ["from": $0.from, "text": $0.text as String] },
        ]
        portal.close()
        return result
    }

    /// IG17, IG09: `blob:` and the way back make WebKit give two documents a process each. The
    /// later one posts until the end; the earlier one comes back meanwhile.
    func swapped() async throws -> Section {
        let late = "const { key } = __t41.sessions.at(-1); __t41.insist([`${key}late`, key]); history.go(-2);"
        return [
            "same URL": try await swapped("index.html", late), "another URL": try await swapped("second.html", late),
            "outside": try await swapped("index.html", "__t41.insist(['\(Relay.started)']); history.back();"),
        ]
    }

    /// Goes to `path` and leaves it with `code`, until messages of the document there come late.
    private func swapped(_ path: String, _ code: String) async throws -> Section {
        let portal = try await open(appA, relayed: true, unguarded: true)
        guard let relay = portal.relay else { throw ScenarioFailure(detail: "no relay") }
        var rounds: [Section] = []
        var firsts: [Int] = []
        var isLate = false
        while !isLate, rounds.count < 6 {
            firsts.append(relay.phases.count)
            try await portal.page.leave(toBlob)
            try await portal.page.leave("location.href = '\(portal.portal.identity.origin)/\(path)'")
            let leaving = try await portal.page.describe()
            try await portal.page.leave(code)
            try await settle()
            let current = portal.channel.generation ?? "none"
            portal.channel.send("for generation \(current)", to: current)
            let back = try await portal.page.describe()
            // A document that never started receives nothing.
            let log = (back["starts"] as? [Any])?.isEmpty == false ? try await portal.page.log(1) : []
            rounds.append(["leaving": leaving, "back": back, "log": log])
            let left = (leaving["starts"] as? [[String]])?.last?.first ?? "none"
            isLate = ["text \(left)", "start"].contains { relay.phases.last?.messages[$0] != nil }
        }
        for (round, first) in firsts.enumerated() {
            let last = round + 1 < firsts.count ? firsts[round + 1] : relay.phases.count
            rounds[round]["phases"] = relay.phases[first..<last].map { phase in
                ["event": phase.event, "generation": phase.generation ?? "none", "messages": phase.messages] as Section
            }
        }
        var texts: [String: Int] = [:]
        for text in portal.host.texts { texts[text.from, default: 0] += 1 }
        let result: Section = ["rounds": rounds, "texts": texts, "calls": portal.host.calls, "counts": portal.channel.report]
        portal.close()
        return result
    }

    /// IG18: what is left of a Portal, its page and its bridge, although a request is open and a call has no answer.
    func released() async throws -> Section {
        @MainActor final class Left {
            weak var portal: Portal?
            weak var webView: WKWebView?
            weak var channel: GuestChannel?
            weak var host: RecordingHost?

            /// What the WebView showed when the bridge ended.
            var shown = "nothing"
        }
        func open(closing: Bool) async throws -> (Left, Section) {
            let left = Left()
            let recorded = try await self.open(appA) { bridge in
                Observed(bridge, onInstall: { left.webView = $0 }, onRetire: { left.shown = left.webView?.url?.absoluteString ?? "nothing" })
            }
            let pending = try await recorded.page.start("return (await window.moonpool.connect()).call('portal.ping')")
            _ = try await wait(for: "the pending call") { recorded.host.texts.isEmpty ? nil : true }
            let before: Section = [
                "pending": try await recorded.page.outcome(pending) ?? "pending", "counts": recorded.channel.report,
            ]
            recorded.portal.removeFromSuperview()
            if closing { recorded.portal.close() }
            (left.portal, left.channel, left.host) = (recorded.portal, recorded.channel, recorded.host)
            return (left, before)
        }
        var result: Section = [:]
        for (name, closing) in [("closed", true), ("let go", false)] {
            let (left, before) = try await open(closing: closing)
            let released = try await wait(for: "the release of a Portal that was \(name)", seconds: 5) {
                left.portal == nil && left.webView == nil && left.channel == nil && left.host == nil ? true : nil
            }
            result[name] = ["before": before, "shown": left.shown, "released": released]
        }
        return result
    }
}
