import CryptoKit
import Foundation
import MoonpoolNativeHTTP
import os

typealias Section = [String: Any]
struct ScenarioFailure: Error { let detail: String }

@MainActor
func wait<Value>(for what: String, seconds: Double = 10, every pause: Duration = .milliseconds(2), _ read: () async throws -> Value?) async throws -> Value {
    let deadline = ContinuousClock.now + .seconds(seconds)
    while true {
        if let value = try await read() { return value }
        guard ContinuousClock.now < deadline else { throw ScenarioFailure(detail: "timed out waiting for \(what)") }
        try await Task.sleep(for: pause)
    }
}

/// A Portal without a page: the parameters are prepared as the kernel would.
@MainActor
final class DesktopBench: ServiceBench {
    final class Open {
        let services: NativeServices
        let document = OSAllocatedUnfairLock(initialState: 1)
        init(_ services: NativeServices) { self.services = services }
    }
    let sessions = NativeSessions(), failing = NativeSessions(clear: failingOnce())
    let places: [String: String]
    var portals: [String: Open] = [:]
    let client = URLSession(configuration: .ephemeral, delegate: Trusting(), delegateQueue: nil)
    init(_ places: [String: String]) { self.places = places }

    func open(_ name: String, _ described: Section) async throws {
        let origins = ServiceOrigins(described["services"] as! [String])!
        let session = (described["sessions"] as? String == "clear fails" ? failing : sessions).of(described["app"] as! String)
        portals[name] = Open(NativeServices(session: session, origins: origins))
    }
    func close(_ name: String) { portals.removeValue(forKey: name)!.document.withLock { $0 = 0 } }
    func reload(_ name: String) async throws { portals[name]!.document.withLock { $0 += 1 } }

    func call(_ name: String, _ method: String, _ parameters: Section) async throws -> CallOutcome {
        let portal = portals[name]!
        var prepared = parameters
        if method == "http.request" {
            prepared["method"] = prepared["method"] ?? "GET"; prepared["credentials"] = prepared["credentials"] ?? "include"
            if let headers = prepared["headers"] as? [String: String] {
                prepared["headers"] = Dictionary(uniqueKeysWithValues: headers.map { ($0.lowercased(), $1.trimmingCharacters(in: CharacterSet(charactersIn: " \t"))) })
            }
        }
        if method == "cookies.set" { prepared["path"] = prepared["path"] ?? "/" }
        let text = String(decoding: try JSONSerialization.data(withJSONObject: prepared), as: UTF8.self)
        if ProcessInfo.processInfo.environment["BENCH_TRACE"] != nil { print(ContinuousClock.now, name, method, (prepared["url"] as? String)?.suffix(60) ?? ""); fflush(stdout) }
        let document = portal.document, current = document.withLock { $0 }
        let answer = OSAllocatedUnfairLock<[String?]>(initialState: [])
        portal.services.start(method, text, isCurrent: { document.withLock { $0 } == current }, answer: { given in answer.withLock { $0.append(given) } })
        return {
            let given = answer.withLock { $0 }
            guard let first = given.first else { return nil }
            precondition(given.count == 1, "answered twice")
            guard let first else { return ["kind": "failed"] }
            var outcome = try JSONSerialization.jsonObject(with: Data(first.utf8)) as! Section
            // JSONSerialization drops a byte order mark at the start of a string.
            struct Text: Decodable { struct Result: Decodable { let bodyText: String? }; let result: Result? }
            if var result = outcome["result"] as? Section, let text = try JSONDecoder().decode(Text.self, from: Data(first.utf8)).result?.bodyText {
                result["bodyText"] = text; outcome["result"] = result
            }
            return Self.shown(outcome)
        }
    }

    private static func shown(_ outcome: Section) -> Section {
        guard var result = outcome["result"] as? Section else { return outcome }
        if let text = result["bodyText"] as? String, text.utf16.count > 1000 || text.utf16.first == 0xFEFF {
            let hash = Array(text.utf16).withUnsafeBytes { SHA256.hash(data: $0) }.map { String(format: "%02x", $0) }.joined()
            result["bodyText"] = ["length": text.utf16.count, "sha256": hash] as Section
        }
        return ["value": result]
    }

    func control(_ path: String) async throws {
        let (_, response) = try await client.data(from: URL(string: places["control"]! + path)!)
        guard (response as! HTTPURLResponse).statusCode == 200 else { throw ScenarioFailure(detail: "the fixture did not see \(path)") }
    }
}

final class Trusting: NSObject, URLSessionDelegate {
    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge) async -> (URLSession.AuthChallengeDisposition, URLCredential?) {
        (.useCredential, challenge.protectionSpace.serverTrust.map(URLCredential.init(trust:)))
    }
}

@main @MainActor struct Main {
    static func main() async throws {
        let arguments = CommandLine.arguments
        let input = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: arguments[1]))) as! Section
        let places = input["places"] as! [String: String]
        let file = input["file"] as! Section, bench = DesktopBench(places)
        var outcomes: Section = try await ServiceCases(file, places: places, bench: bench).run()
        outcomes["registrations"] = (file["registrations"] as! [Section]).map { tried in
            ServiceOrigins((tried["services"] as! [String]).map { places.reduce($0) { $0.replacingOccurrences(of: "{\($1.key)}", with: $1.value) } }) != nil
        }
        // The host app comes back: the fixture then looks which connections are still open.
        _ = try await bench.client.data(from: URL(string: places["main"]! + "/s?case=C10-host&step=after")!)
        try JSONSerialization.data(withJSONObject: outcomes, options: [.sortedKeys]).write(to: URL(fileURLWithPath: arguments[2]))
    }
}
