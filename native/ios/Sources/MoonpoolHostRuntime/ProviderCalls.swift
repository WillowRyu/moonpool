/// SPEC §4.8.1: which provider calls of one Portal run, over all of its documents, and which wait for a place. At most
/// six run at a time, and six of `http.request` besides them. Short calls can ask for long answers, so this is what
/// limits the memory that a page can take with them.
///
/// It only keeps the order and the places. Whoever uses it starts the providers, and keeps other threads out.
struct ProviderCalls<Call: CountedCall>: Sendable {
    private struct Group {
        /// SPEC allows twice that, but all of it is in the memory of the host app.
        private static var maxUnits: Int { 4_194_304 }
        private static var maxCalls: Int { 6 }
        private var calls = 0
        private var units = 0

        func hasPlace(for call: Call) -> Bool { calls < Self.maxCalls && units + call.units <= Self.maxUnits }

        mutating func add(_ call: Call) {
            calls += 1
            units += call.units
        }

        mutating func remove(_ running: Running) {
            calls -= 1
            units -= running.units
        }
    }

    /// What still has to end before a call gives its place back. It does not hold what the provider works with.
    private struct Running {
        let units: Int
        let isRequest: Bool
        var provider = true
        var response = true
    }

    /// For `http.request`, and for everything else.
    private var groups = [true: Group(), false: Group()]

    /// In the order of their arrival.
    private var waiting: [Call] = []
    private var running: [Call.ID: Running] = [:]

    /// `call` waits from now on.
    mutating func add(_ call: Call) { waiting.append(call) }

    /// The next call that has to start now, if there is one. It has its place from here on.
    mutating func next() -> Call? {
        // Only a request that waits holds up nobody. Otherwise an upload would stop the storage.
        guard let index = waiting.firstIndex(where: { groups[$0.isRequest]!.hasPlace(for: $0) || !$0.isRequest }),
              groups[waiting[index].isRequest]!.hasPlace(for: waiting[index]) else { return nil }
        let call = waiting.remove(at: index)
        groups[call.isRequest]!.add(call)
        running[call.id] = Running(units: call.units, isRequest: call.isRequest)
        return call
    }

    /// Nothing that the provider has begun for this call goes on.
    mutating func providerEnded(_ id: Call.ID) {
        running[id]?.provider = false
        giveBack(id)
    }

    /// The response to this call has left the host, or nobody will get one.
    mutating func responseGone(_ id: Call.ID) {
        running[id]?.response = false
        giveBack(id)
    }

    private mutating func giveBack(_ id: Call.ID) {
        guard let ending = running[id], !ending.provider, !ending.response else { return }
        running[id] = nil
        groups[ending.isRequest]!.remove(ending)
    }

    /// This call will not start any more. Nothing happens if it does not wait.
    mutating func withdraw(_ id: Call.ID) { waiting.removeAll { $0.id == id } }

    /// Returns the calls that waited, which nobody starts any more. Those that run keep their places until their provider has ended.
    mutating func endDocument() -> [Call] {
        for id in Array(running.keys) { responseGone(id) }
        defer { waiting = [] }
        return waiting
    }
}

/// What `ProviderCalls` has to know of a call.
protocol CountedCall: Identifiable, Sendable where ID: Sendable {
    /// The length of the guest text that asks for the call.
    var units: Int { get }
    var isRequest: Bool { get }
}
