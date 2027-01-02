import Foundation

/// For check_t55_limits.py: SPEC §4.8.1 for one Portal, first rule by rule and then at random next to a slow model. The
/// rules are those of native/android/check_limits.kt.
private let longest = 4_194_304
private let heldUnits = 9_437_184

private struct Named: CountedCall, Equatable, CustomStringConvertible {
    let id: String
    var units = 100
    var isRequest: Bool { id.hasPrefix("http") }
    var description: String { id }
}

extension ProviderCalls where Call == Named {
    /// Adds these calls, and then gives places to as many as can have one.
    fileprivate mutating func arrive(_ calls: [Named]) -> [Named] {
        for call in calls { add(call) }
        return started()
    }

    fileprivate mutating func started() -> [Named] {
        var started: [Named] = []
        while let call = next() { started.append(call) }
        return started
    }

    fileprivate mutating func finish(_ call: Named) {
        providerEnded(call.id)
        responseGone(call.id)
    }
}

@main
private struct Check {
    nonisolated(unsafe) static var failures: [String] = []
    nonisolated(unsafe) static var checks = 0

    static func expect<Value: Equatable>(_ expected: Value, _ actual: Value, _ what: @autoclosure () -> String) {
        checks += 1
        if expected != actual { failures.append("\(what()): expected \(expected), got \(actual)") }
    }

    private static func named(_ kind: String, _ range: Range<Int>, units: Int = 100) -> [Named] {
        range.map { Named(id: "\(kind)\($0)", units: units) }
    }

    private static let rules: KeyValuePairs<String, @Sendable () -> Void> = [
        "six calls run at a time, and six http.request besides them": {
            var calls = ProviderCalls<Named>()
            let others = named("get", 0..<7), requests = named("http", 0..<7)
            expect(others.dropLast() + requests.dropLast(), calls.arrive(others.dropLast() + requests.dropLast()), "the first twelve")
            expect([], calls.arrive([requests[6], others[6]]), "the thirteenth and the fourteenth")
            calls.finish(others[2])
            expect([others[6]], calls.started(), "after another call")
            calls.finish(requests[5])
            expect([requests[6]], calls.started(), "after a request")
        },
        "a call that waits holds up every later one, and a request that waits nobody": {
            var calls = ProviderCalls<Named>()
            let requests = named("http", 0..<6)
            _ = calls.arrive(requests)
            expect("[get0]", "\(calls.arrive([Named(id: "http6"), Named(id: "get0")]))", "a request waits")
            let others = named("get", 1..<6)
            _ = calls.arrive(others)
            calls.finish(requests[0])
            expect("[http6]", "\(calls.started())", "the request that came first")
            calls.finish(requests[1])
            expect("[]", "\(calls.arrive([Named(id: "get6"), Named(id: "http7"), Named(id: "get7")]))", "a request with a free place behind a call without one")
            calls.finish(others[0])
            expect("[get6, http7]", "\(calls.started())", "both in their order")
        },
        "the guest texts of a group have 4,194,304 units together, which is one of the longest": {
            for kind in ["get", "http"] {
                var calls = ProviderCalls<Named>()
                let first = Named(id: "\(kind)0", units: longest)
                let later = [(1, longest - 1), (2, 1), (3, 1)].map { Named(id: "\(kind)\($0)", units: $1) }
                expect("[\(kind)0]", "\(calls.arrive([first] + later))", "\(kind), one alone")
                calls.finish(first)
                expect("[\(kind)1, \(kind)2]", "\(calls.started())", "\(kind), exactly")
            }
        },
        "a short request passes a long one that waits": {
            var calls = ProviderCalls<Named>()
            let long = named("http", 0..<3, units: 1_500_000)
            expect("[http0, http1, http3]", "\(calls.arrive(long + [Named(id: "http3")]))", "started")
            calls.finish(long[0])
            expect("[http2]", "\(calls.started())", "the long one")
        },
        "a call keeps its place until its provider has ended and its response is gone": {
            for endsFirst in [true, false] {
                var calls = ProviderCalls<Named>()
                let running = named("get", 0..<6)
                _ = calls.arrive(running + [Named(id: "get6")])
                if endsFirst { calls.providerEnded("get0") } else { calls.responseGone("get0") }
                expect("[]", "\(calls.started())", "after the one")
                if endsFirst { calls.responseGone("get0") } else { calls.providerEnded("get0") }
                expect("[get6]", "\(calls.started())", "after both")
                calls.finish(running[0])
                calls.add(Named(id: "get7"))
                expect("[]", "\(calls.started())", "a place is given back once")
            }
        },
        "a call that is withdrawn never starts": {
            var calls = ProviderCalls<Named>()
            let requests = named("http", 0..<8)
            _ = calls.arrive(requests)
            for id in ["http6", "http6", "http0"] { calls.withdraw(id) }
            expect("[]", "\(calls.started())", "one that runs keeps its place")
            calls.finish(requests[0])
            expect("[http7]", "\(calls.started())", "the next")
            calls.finish(requests[1])
            expect("[]", "\(calls.started())", "nothing is left of it")
        },
        "a new document finds no calls that wait, and the places that are still taken": {
            var calls = ProviderCalls<Named>()
            let old = named("old", 0..<8)
            _ = calls.arrive(old)
            calls.providerEnded("old0")
            calls.responseGone("old1")
            expect(Array(old.suffix(2)), calls.endDocument(), "dropped")
            // Nobody waits for the response of the first any more. The providers of the others go on.
            expect("[new0]", "\(calls.arrive(named("new", 0..<3)))", "at once")
            calls.providerEnded("old1")
            expect("[new1]", "\(calls.started())", "after the provider of an old call")
            calls.providerEnded("old5")
            expect("[new2]", "\(calls.started())", "after another")
            expect([], calls.endDocument(), "nothing waits")
        },
        "the host holds 1,100 texts and 9,437,184 units": {
            let held = HeldTexts()
            let rooms = (0..<1_100).map { _ in held.take(1)! }
            expect(true, held.take(0) == nil, "one text more")
            rooms[7].free()
            rooms[7].free()
            let long = held.take(1)!
            expect(true, held.take(1) == nil, "a room is given back once")
            for room in rooms { room.free() }
            long.free()
            let two = (0..<2).map { _ in held.take(longest)! }
            expect(true, held.take(heldUnits - 2 * longest + 1) == nil, "one unit more")
            let rest = held.take(heldUnits - 2 * longest)!
            expect(true, held.take(1) == nil, "nothing is left")
            two[0].free()
            expect(true, held.take(longest) != nil, "the room of the first")
            rest.free()
        },
        "an answer takes the room of its text, also if it is longer": {
            let held = HeldTexts()
            let long = held.take(longest)!, other = held.take(longest)!, rest = held.take(heldUnits - 2 * longest)!
            rest.keep(heldUnits - 2 * longest + 300)
            expect(true, held.take(0) == nil, "a host beyond the limit")
            long.keep(100)
            expect(true, held.take(longest - 100 - 300 + 1) == nil, "one unit more")
            expect(true, held.take(longest - 100 - 300) != nil, "the rest of the first")
            other.free()
            other.keep(5)
            expect(true, held.take(longest) != nil, "a room that was given back keeps nothing")
            let again = HeldTexts()
            let room = again.take(70)!
            room.keep(90)
            room.free()
            expect(true, (0..<2).allSatisfy { _ in again.take(longest) != nil }, "nothing is left of an answer that has gone")
            expect(true, again.take(heldUnits - 2 * longest) != nil && again.take(1) == nil, "and not too much is given back")
            let many = HeldTexts()
            let rooms = (0..<1_100).map { _ in many.take(1)! }
            rooms[0].keep(2)
            expect(true, many.take(0) == nil, "an answer is one of 1,100 as well")
        },
        "nothing of a document that has ended counts": {
            let held = HeldTexts()
            let old = (0..<1_100).map { _ in held.take(8_000)! }
            held.clear()
            let new = (0..<1_100).map { _ in held.take(8_000)! }
            for room in old { room.free() }
            for room in old { room.keep(0) }
            expect(true, held.take(0) == nil, "what the old texts give back")
            expect(1_100, new.count, "the new ones")
        },
    ]

    /// What SPEC says, written down as directly as possible.
    private struct Model {
        var waiting: [Named] = []
        var running: [Named] = []
        var ended: Set<String> = []
        var gone: Set<String> = []

        func hasPlace(_ call: Named) -> Bool {
            let group = running.filter { $0.isRequest == call.isRequest }
            return group.count < 6 && group.reduce(0) { $0 + $1.units } + call.units <= 4_194_304
        }

        mutating func started() -> [Named] {
            var started: [Named] = []
            while let index = waiting.indices.first(where: { index in
                hasPlace(waiting[index]) && waiting[..<index].allSatisfy { $0.isRequest && !hasPlace($0) }
            }) {
                running.append(waiting.remove(at: index))
                started.append(running.last!)
            }
            return started
        }

        mutating func settle() { running.removeAll { ended.contains($0.id) && gone.contains($0.id) } }
    }

    private struct Generator: RandomNumberGenerator {
        var state: UInt64
        mutating func next() -> UInt64 {
            state &+= 0x9E37_79B9_7F4A_7C15
            var mixed = state
            mixed = (mixed ^ (mixed >> 30)) &* 0xBF58_476D_1CE4_E5B9
            mixed = (mixed ^ (mixed >> 27)) &* 0x94D0_49BB_1331_11EB
            return mixed ^ (mixed >> 31)
        }
    }

    private static func compareAtRandom(_ seed: UInt64) {
        var random = Generator(state: seed)
        var calls = ProviderCalls<Named>()
        var model = Model()
        for step in 0..<400 {
            let at = "seed \(seed), step \(step)"
            switch Int.random(in: 0..<10, using: &random) {
            case 0...4:
                let isLong = Int.random(in: 0..<3, using: &random) == 0
                let units = Int.random(in: 0..<(isLong ? longest + 1 : 1_000), using: &random)
                let call = Named(id: "\(Bool.random(using: &random) ? "http" : "get")\(step)", units: units)
                calls.add(call)
                model.waiting.append(call)
            case 5...6:
                guard let call = model.running.filter({ !model.ended.contains($0.id) }).randomElement(using: &random) else { break }
                calls.providerEnded(call.id)
                model.ended.insert(call.id)
            case 7...8:
                guard let call = model.running.filter({ !model.gone.contains($0.id) }).randomElement(using: &random) else { break }
                calls.responseGone(call.id)
                model.gone.insert(call.id)
            default:
                if Int.random(in: 0..<8, using: &random) == 0 {
                    expect(model.waiting, calls.endDocument(), "\(at), the end of the document")
                    model.waiting = []
                    model.gone.formUnion(model.running.map(\.id))
                } else if let call = (model.waiting + model.running).randomElement(using: &random) {
                    model.waiting.removeAll { $0 == call }
                    calls.withdraw(call.id)
                }
            }
            model.settle()
            expect(model.started(), calls.started(), at)
        }
    }

    static func main() {
        for (name, rule) in rules {
            let before = failures.count
            rule()
            if failures.count > before { print("FAILED \(name)") }
        }
        for seed in 1...3_000 { compareAtRandom(UInt64(seed)) }
        for failure in failures.prefix(20) { print(failure) }
        print(failures.isEmpty ? "\(checks) checks: the host keeps to the limits" : "\(failures.count) of \(checks) checks failed")
        exit(failures.isEmpty ? 0 : 1)
    }
}
