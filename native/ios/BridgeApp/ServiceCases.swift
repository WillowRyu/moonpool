import Foundation
import MoonpoolNativeHTTP
import os

extension [String: String] {
    /// Puts places for the names in braces, for example an origin for `main`.
    func fill(_ text: String) -> String {
        reduce(text) { $0.replacingOccurrences(of: "{\($1.key)}", with: $1.value) }
    }
}

/// What empties a jar in the Portals whose clear fails. It fails only once, and that has to be enough.
func failingOnce() -> @Sendable (inout CookieJar) throws -> Void {
    let failed = OSAllocatedUnfairLock(initialState: false)
    return { jar in
        let isFirst = failed.withLock { failed in
            defer { failed = true }
            return !failed
        }
        if isFirst { throw CocoaError(.featureUnsupported) }
        jar = CookieJar()
    }
}

extension URLSessionConfiguration {
    private static let proxyPort = OSAllocatedUnfairLock<Int?>(initialState: nil)

    /// Gives every new ephemeral configuration this proxy, as if the settings of the device named it.
    fileprivate static func useProxy(_ port: Int?) {
        proxyPort.withLock { $0 = port }
        method_exchangeImplementations(
            class_getClassMethod(self, #selector(getter: ephemeral))!, class_getClassMethod(self, #selector(getter: proxied))!)
    }

    @objc private dynamic class var proxied: URLSessionConfiguration {
        let configuration = self.proxied // After the exchange, this is the system's getter.
        configuration.connectionProxyDictionary = [
            "HTTPSEnable": 1, "HTTPSProxy": "127.0.0.1", "HTTPSPort": proxyPort.withLock { $0! },
        ]
        return configuration
    }
}

/// Reads the outcome of a call that has been started. It is nil until the call has ended.
typealias CallOutcome = () async throws -> Section?

/// What the service cases do with a Portal. `ServiceScenarios` does it in the pages of this app.
@MainActor
protocol ServiceBench {
    /// Opens a Portal as the case file describes it.
    func open(_ name: String, _ described: Section) async throws

    func close(_ name: String)

    /// Replaces the document of a Portal.
    func reload(_ name: String) async throws

    func call(_ name: String, _ method: String, _ parameters: Section) async throws -> CallOutcome

    /// Asks the control listener of the fixture, and returns once it has answered.
    func control(_ path: String) async throws
}

/// Does what the service cases say, step by step, and reports what came of each step. It does
/// not know what should: verify_t43_services.py compares the report, and what the service
/// received, with the cases. Those whose requests somebody else makes are left out.
@MainActor
final class ServiceCases {
    /// The Portals that stay open. Cases open and close the others.
    private static let standing = ["A1", "A2", "B"]

    private let file: Section
    private let places: [String: String]
    private let bench: any ServiceBench

    /// The calls that have not been waited for, by the names of their requests.
    private var later: [String: CallOutcome] = [:]

    init(_ file: Section, places: [String: String], bench: any ServiceBench) {
        self.file = file
        self.places = places
        self.bench = bench
    }

    func run() async throws -> Section {
        for name in Self.standing { try await open(name) }
        var outcomes: Section = [:]
        for described in file["cases"] as! [Section] where described["by"] == nil {
            // The first case sees what an earlier process has left. Every other one begins without cookies.
            if !outcomes.isEmpty {
                for name in ["A1", "B"] { _ = try await end(of: bench.call(name, "http.resetSession", [:])) }
            }
            let id = described["id"] as! String
            var seen: [Any] = []
            for step in described["steps"] as! [Section] { seen.append(try await perform(step, in: id) ?? NSNull()) }
            outcomes[id] = seen
        }
        Self.standing.forEach(bench.close)
        return outcomes
    }

    /// The outcome of the call that the step makes or waits for, if it does.
    private func perform(_ step: Section, in id: String) async throws -> Section? {
        func name(_ kind: String) -> String? { step[kind] as? String }
        if let portal = name("open") {
            try await open(portal)
        } else if let portal = name("close") {
            bench.close(portal)
        } else if let portal = name("reload") {
            try await bench.reload(portal)
        } else if let isOn = step["proxy"] as? Bool {
            URLSessionConfiguration.useProxy(isOn ? URL(string: places["proxy"]!)!.port : nil)
        } else if let milliseconds = step["wait"] as? Int {
            try await Task.sleep(for: .milliseconds(milliseconds))
        } else if let request = name("held") {
            try await bench.control("/held?case=\(id)&step=\(request)")
        } else if let request = name("release") {
            try await bench.control("/release?case=\(id)&step=\(request)")
        } else if let request = name("answered") {
            return try await end(of: later.removeValue(forKey: request)!)
        } else if step["later"] != nil {
            later[name("request")!] = try await start(step, in: id)
        } else if let text = name("until") {
            // Without the closure's type, `wait` would take the first nil for this function's `Section?`.
            return try await wait(for: "\(text) in \(id)") { () -> Section? in
                let outcome = try await end(of: start(step, in: id))
                return "\(outcome)".contains(text) ? outcome : nil
            }
        } else {
            return try await end(of: start(step, in: id))
        }
        return nil
    }

    private func open(_ name: String) async throws {
        var described = (file["portals"] as! [String: Section])[name]!
        described["services"] = (described["services"] as! [String]).map(places.fill)
        try await bench.open(name, described)
    }

    private func start(_ step: Section, in id: String) async throws -> CallOutcome {
        var parameters = step["params"] as? Section ?? [:]
        let method = step["call"] as? String ?? "http.request"
        if method != "http.resetSession", parameters["url"] == nil {
            let url = places.fill(step["url"] as? String ?? "{main}/s")
            parameters["url"] = (step["request"] as? String).map { "\(url)?case=\(id)&step=\($0)" } ?? url
        }
        // For the cases that try the limits.
        let size = step["size"] as? [String: Int] ?? [:]
        if let length = size["url"] {
            parameters["url"] = "\(parameters["url"]!)&".padding(toLength: length, withPad: "a", startingAt: 0)
        }
        if let length = size["headers"] {
            // One field counts 32 octets besides its text.
            parameters["headers"] = ["x": String(repeating: "a", count: length - 33)]
        }
        return try await bench.call(step["in"] as! String, method, parameters)
    }

    private func end(of outcome: CallOutcome) async throws -> Section {
        try await wait(for: "the end of a call", seconds: 30, outcome)
    }
}
