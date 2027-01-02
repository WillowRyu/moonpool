import XCTest

/// Eyes and a finger for run_t58.py. The only test here never ends by itself: it takes one line of JSON after the other from a
/// connection on this machine, does what it says with what every UI test can use, and answers with one line. The app knows nothing of this.
final class Driver: XCTestCase {
    /// What XCTest has found wrong with the last command, such as a text for which there is no keyboard.
    private nonisolated(unsafe) var problem: String?

    /// It goes to the caller, who judges. This test itself does not fail. Mere warnings, such as one about threads, are not of interest.
    override func record(_ issue: XCTIssue) {
        if issue.isFailure { problem = issue.compactDescription }
    }

    private struct Command: Decodable {
        let verb: String
        var app = "com.example.corner"
        var text: String?
        var points: [Double]?
        /// How long the finger stays where it has come down.
        var seconds: Double?

        private enum CodingKeys: CodingKey { case verb, app, text, points, seconds }

        init(from decoder: any Decoder) throws {
            let values = try decoder.container(keyedBy: CodingKeys.self)
            verb = try values.decode(String.self, forKey: .verb)
            app = try values.decodeIfPresent(String.self, forKey: .app) ?? app
            text = try values.decodeIfPresent(String.self, forKey: .text)
            points = try values.decodeIfPresent([Double].self, forKey: .points)
            seconds = try values.decodeIfPresent(Double.self, forKey: .seconds)
        }
    }

    @MainActor
    func testServe() throws {
        continueAfterFailure = true
        let port = UInt16(ProcessInfo.processInfo.environment["DRIVER_PORT"] ?? "")!
        let server = socket(AF_INET, SOCK_STREAM, 0)
        var yes: Int32 = 1
        setsockopt(server, SOL_SOCKET, SO_REUSEADDR, &yes, socklen_t(MemoryLayout<Int32>.size))
        var address = sockaddr_in()
        address.sin_family = sa_family_t(AF_INET)
        address.sin_port = port.bigEndian
        address.sin_addr.s_addr = inet_addr("127.0.0.1")
        let bound = withUnsafePointer(to: &address) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(server, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) }
        }
        XCTAssertEqual(bound, 0, "the port is taken")
        listen(server, 1)
        let caller = accept(server, nil, nil)
        let lines = fdopen(caller, "r+")!
        while let line = readLine(lines) {
            let answer: Any
            problem = nil
            do {
                let done = try carryOut(JSONDecoder().decode(Command.self, from: line))
                answer = problem.map { ["failed": $0] } ?? done
            } catch {
                answer = ["failed": String(describing: error)]
            }
            let text = try JSONSerialization.data(withJSONObject: answer) + Data("\n".utf8)
            _ = text.withUnsafeBytes { write(caller, $0.baseAddress!, text.count) }
        }
    }

    private func readLine(_ file: UnsafeMutablePointer<FILE>) -> Data? {
        var line: UnsafeMutablePointer<CChar>?
        var room = 0
        defer { free(line) }
        let length = getline(&line, &room, file)
        return length > 0 ? Data(bytes: line!, count: length) : nil
    }

    @MainActor
    private func carryOut(_ command: Command) throws -> Any {
        let app = XCUIApplication(bundleIdentifier: command.app)
        func place(_ index: Int) -> XCUICoordinate {
            let points = command.points!
            return app.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: points[index], dy: points[index + 1]))
        }
        switch command.verb {
        case "look":
            var nodes: [[String: Any]] = []
            guard app.state == .runningForeground else { return ["state": app.state.rawValue, "nodes": nodes] }
            let window = try app.snapshot()
            collect(window, within: window.frame, ofPage: false, into: &nodes)
            return ["state": app.state.rawValue, "nodes": nodes]
        case "activate": app.activate()
        case "tap": place(0).tap()
        case "tap twice": place(0).doubleTap()
        case "press": place(0).press(forDuration: command.seconds ?? 1)
        case "drag": place(0).press(forDuration: command.seconds ?? 0.05, thenDragTo: place(2), withVelocity: .default, thenHoldForDuration: 0.1)
        case "type": app.typeText(command.text!)
        case "home": XCUIDevice.shared.press(.home)
        case "turn": XCUIDevice.shared.orientation = command.text == "landscape" ? .landscapeLeft : .portrait
        default: throw XCTSkip("no such verb")
        }
        return ["done": true]
    }

    /// Each thing, with the part of it that can be seen, and where all of it is from top to bottom. What is outside of its window, or of
    /// something around it that scrolls, cannot be seen and has no size.
    @MainActor
    private func collect(_ node: any XCUIElementSnapshot, within visible: CGRect, ofPage: Bool, into nodes: inout [[String: Any]]) {
        let seen = node.frame.intersection(visible)
        let frame = seen.isNull ? .zero : seen
        nodes.append([
            "kind": node.elementType.rawValue, "name": node.identifier, "label": node.label, "value": node.value.map { String(describing: $0) } ?? "",
            "hint": node.placeholderValue ?? "", "enabled": node.isEnabled, "page": ofPage,
            "frame": [frame.minX, frame.minY, frame.width, frame.height, node.frame.minY, node.frame.maxY].map { $0.isFinite ? $0 : 0 },
        ])
        // Nobody needs the single keys, and a button says itself what it does.
        if [.keyboard, .button].contains(node.elementType) { return }
        let cuts = [.window, .scrollView, .webView, .collectionView, .table].contains(node.elementType)
        for child in node.children {
            collect(child, within: cuts ? seen : visible, ofPage: ofPage || node.elementType == .webView, into: &nodes)
        }
    }
}
