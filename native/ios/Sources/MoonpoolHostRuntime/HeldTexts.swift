import os

/// SPEC §4.8.1: what the host holds for one Portal at a time besides the calls that run. These are guest texts that the
/// kernel has not read, calls that wait, each with the length of its guest text, and answers of the kernel itself that
/// have not left the host. A page can make as many as it likes, so there is a limit. Any thread.
final class HeldTexts: Sendable {
    /// Exactly what the client lets a page have unanswered, so that no client of the library loses a text.
    private static let maxTexts = 1_100
    private static let maxUnits = 9_437_184

    private struct State {
        var texts = 0
        var units = 0

        /// How often everything was dropped. What was taken before counts no more.
        var drops = 0
    }

    private let state = OSAllocatedUnfairLock(initialState: State())

    /// The room for one text.
    final class Room: Sendable {
        private let held: HeldTexts
        private let since: Int

        /// The length of what is in it, or nil once it has been given back.
        private let units: OSAllocatedUnfairLock<Int?>

        fileprivate init(_ held: HeldTexts, since: Int, _ length: Int) {
            self.held = held
            self.since = since
            units = OSAllocatedUnfairLock(initialState: length)
        }

        var length: Int { units.withLock { $0 ?? 0 } }

        /// An answer of `length` units takes the place of the text. It may be longer than the limit allows a text to be.
        func keep(_ length: Int) { change(to: length) }

        func free() { change(to: nil) }

        private func change(to new: Int?) {
            units.withLock { units in
                guard let old = units else { return }
                units = new
                held.state.withLock { state in
                    guard state.drops == since else { return }
                    state.units += (new ?? 0) - old
                    if new == nil { state.texts -= 1 }
                }
            }
        }
    }

    /// Nil if there is no room for a guest text of `length` units: it has to be dropped.
    func take(_ length: Int) -> Room? {
        state.withLock { state in
            guard state.texts < Self.maxTexts, state.units + length <= Self.maxUnits else { return nil }
            state.texts += 1
            state.units += length
            return Room(self, since: state.drops, length)
        }
    }

    /// The document has ended, and everything that was held for it has been dropped.
    func clear() {
        state.withLock { state in
            state.drops += 1
            state.texts = 0
            state.units = 0
        }
    }
}
