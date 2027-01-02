import Foundation
import JavaScriptCore

/// Makes one virtual machine on a thread with a run loop. JavaScriptCore collects the garbage of a machine with timers on
/// the run loop of the thread that has made it, also while nobody calls the machine. A dispatch queue has none: the
/// garbage of one long guest text, up to 125 MB, would stay until the next text (ADR 0065).
///
/// Only the timers use this thread. Everything else uses the machine on the queue of its runtime.
final class MachineThread: @unchecked Sendable {
    private let isReady = DispatchSemaphore(value: 0)
    private var loop: CFRunLoop?
    private var machine: JSVirtualMachine?

    /// Starts the thread and waits for the machine, which it does not keep.
    func makeMachine() -> JSVirtualMachine? {
        let thread = Thread { [self] in
            loop = CFRunLoopGetCurrent()
            autoreleasepool { machine = JSVirtualMachine() }
            // Without a source the run loop would end at once.
            var context = CFRunLoopSourceContext()
            CFRunLoopAddSource(loop, CFRunLoopSourceCreate(nil, 0, &context), .defaultMode)
            isReady.signal()
            CFRunLoopRun()
        }
        thread.name = "org.moonpool.host.machine"
        thread.start()
        isReady.wait()
        defer { machine = nil }
        return machine
    }

    /// Ends the thread. Nothing of the machine is left by then.
    func end() {
        guard let loop else { return }
        CFRunLoopPerformBlock(loop, CFRunLoopMode.defaultMode.rawValue) { CFRunLoopStop(loop) }
        CFRunLoopWakeUp(loop)
    }
}
