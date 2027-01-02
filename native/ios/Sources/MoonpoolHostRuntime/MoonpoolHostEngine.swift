import Foundation
import os

/// The app-wide owner of the Portal host runtimes (ADR 0025). One engine is
/// live per process. Each Portal gets its own virtual machine, context and
/// serial queue through `createPortalRuntime`; guest code never runs here.
public final class MoonpoolHostEngine: Sendable {
    public enum Connection: Sendable {
        case connected(MoonpoolHostEngine)
        case refused(RefusalReason)
    }

    /// JavaScriptCore ships with iOS, so unlike Android there is no
    /// unsupported or missing-feature refusal here. I02 checks the language
    /// features the adapter needs when each runtime loads.
    public enum RefusalReason: String, Sendable {
        case alreadyConnected = "ALREADY_CONNECTED"
        case bundleIntegrity = "BUNDLE_INTEGRITY"
    }

    public enum EngineError: Error, Sendable {
        case closed
    }

    private enum Slot: Sendable {
        case free
        case connecting
        case connected(ObjectIdentifier)
    }

    private struct State: Sendable {
        var closed = false
        var finished = false
        var runtimes: [Int: PortalHostRuntime] = [:]
        var whenClosed: [@Sendable () -> Void] = []
    }

    /// I03: the live engine, or a reservation while one is being connected.
    private static let slot = OSAllocatedUnfairLock<Slot>(initialState: .free)
    /// Runtime ids are unique in the process, so each queue label names one
    /// runtime even across engines.
    private static let lastRuntimeId = OSAllocatedUnfairLock(initialState: 0)

    private let scripts: HostScripts
    private let state = OSAllocatedUnfairLock(initialState: State())

    private init(scripts: HostScripts) {
        self.scripts = scripts
    }

    /// An engine dropped without `close()` still gives up the process slot.
    /// Live runtimes keep their engine alive, so none remain here.
    deinit {
        releaseSlot()
    }

    /// Connects the process's single engine. Every failure is a refusal:
    /// there is no fallback realm. It reads and hashes both scripts on the
    /// calling thread.
    public static func connect() -> Connection {
        let reserved = slot.withLock { slot -> Bool in
            guard case .free = slot else { return false }
            slot = .connecting
            return true
        }
        guard reserved else { return .refused(.alreadyConnected) }
        guard let scripts = HostScripts.load() else {
            slot.withLock { $0 = .free }
            return .refused(.bundleIntegrity)
        }
        let engine = MoonpoolHostEngine(scripts: scripts)
        slot.withLock { $0 = .connected(ObjectIdentifier(engine)) }
        return .connected(engine)
    }

    /// Starts loading a new Portal runtime. `listener` receives every event on
    /// that runtime's own serial queue. Throws `EngineError.closed` after `close`.
    public func createPortalRuntime(listener: any PortalHostListener) throws(EngineError) -> PortalHostRuntime {
        let scripts = self.scripts
        let runtimeId = Self.lastRuntimeId.withLock { last in
            last += 1
            return last
        }
        let runtime: PortalHostRuntime? = state.withLock { state in
            guard !state.closed else { return nil }
            let runtime = PortalHostRuntime(
                runtimeId: runtimeId,
                scripts: scripts,
                listener: listener,
                onRetired: { [self] in forget($0) }
            )
            state.runtimes[runtime.runtimeId] = runtime
            return runtime
        }
        guard let runtime else { throw .closed }
        runtime.start()
        return runtime
    }

    /// For verification: the runtimes that have not finished retiring.
    public var liveRuntimeCount: Int {
        state.withLock { $0.runtimes.count }
    }

    /// Called by each runtime as the last step of its retirement.
    private func forget(_ runtime: PortalHostRuntime) {
        let (unused, last) = state.withLock { state in
            state.runtimes[runtime.runtimeId] = nil
            let isInUse = state.runtimes.values.contains { $0.values?.partition == runtime.values?.partition }
            return (isInUse ? nil : runtime.values, state.closed && state.runtimes.isEmpty)
        }
        if let (storage, partition) = unused { storage.release(partition) }
        if last { finishClose() }
    }

    /// Retires every live runtime. Each releases its own context first; after
    /// the last one, the engine gives up its process slot and a new engine may
    /// connect. `onClosed` runs then, on the thread that finished closing.
    /// Retiring waits for any listener callback already running, so do not
    /// call this from a callback or from a thread a callback waits for.
    public func close(_ onClosed: (@Sendable () -> Void)? = nil) {
        enum Step {
            case answerNow
            case alreadyClosing
            case retire([PortalHostRuntime])
        }
        let step = state.withLock { state -> Step in
            if state.finished { return .answerNow }
            if let onClosed { state.whenClosed.append(onClosed) }
            if state.closed { return .alreadyClosing }
            state.closed = true
            return .retire(Array(state.runtimes.values))
        }
        switch step {
        case .answerNow:
            // Already closed: answer at once instead of never.
            onClosed?()
        case .alreadyClosing:
            return
        case let .retire(live):
            if live.isEmpty {
                finishClose()
            } else {
                for runtime in live {
                    runtime.retire(.engineClosed)
                }
            }
        }
    }

    private func releaseSlot() {
        let me = ObjectIdentifier(self)
        Self.slot.withLock { slot in
            if case let .connected(owner) = slot, owner == me { slot = .free }
        }
    }

    private func finishClose() {
        releaseSlot()
        let callbacks = state.withLock { state -> [@Sendable () -> Void] in
            guard !state.finished else { return [] }
            state.finished = true
            defer { state.whenClosed.removeAll() }
            return state.whenClosed
        }
        for callback in callbacks {
            callback()
        }
    }
}
