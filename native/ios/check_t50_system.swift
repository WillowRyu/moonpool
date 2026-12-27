import Foundation

/// What check_t50_system.c knows of this program, and does to it.
enum System {
    enum Flushed: Int32 { case log, next, directory }

    private static let flushed = unsafeBitCast(symbol("flushed"), to: (@convention(c) (Int32) -> Int32).self)
    private static let fail = unsafeBitCast(symbol("fail_flushes"), to: (@convention(c) (Int32) -> Void).self)
    private static let hold = unsafeBitCast(symbol("hold_readings"), to: (@convention(c) (Int32) -> Void).self)
    private static let held = unsafeBitCast(symbol("held_readings"), to: (@convention(c) () -> Int32).self)

    /// How often one of these was flushed to the medium until now.
    static func flushes(of kind: Flushed) -> Int { Int(flushed(kind.rawValue)) }

    /// From now on every flush fails with this error, or none does.
    static func failFlushes(with error: Int32?) { fail(error ?? 0) }

    /// From now on whoever begins to read cookies waits, until this is told otherwise.
    static func holdReadings(_ isHolding: Bool) { hold(isHolding ? 1 : 0) }
    static var hasHeldReading: Bool { held() > 0 }

    /// Without the library that has these nothing here would mean anything.
    private static func symbol(_ name: String) -> UnsafeMutableRawPointer { dlsym(UnsafeMutableRawPointer(bitPattern: -2), name)! }
}
