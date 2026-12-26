import UIKit

/// A finger on the glass as UIKit hears of it from the system. No public API makes one, so this
/// uses what UIKit and IOKit keep to themselves. For the test app only.
@MainActor
enum Finger {
    private typealias MakeHand = @convention(c) (
        CFAllocator?, UInt64, UInt32, UInt32, UInt32, UInt32, UInt32, Double, Double, Double, Double, Double, Bool, Bool, UInt32
    ) -> Unmanaged<CFTypeRef>
    private typealias MakeFinger = @convention(c) (
        CFAllocator?, UInt64, UInt32, UInt32, UInt32, Double, Double, Double, Double, Double, Double, Double, Double, Double,
        Double, Bool, Bool, UInt32
    ) -> Unmanaged<CFTypeRef>
    private typealias SetInteger = @convention(c) (CFTypeRef, UInt32, Int32) -> Void
    private typealias Append = @convention(c) (CFTypeRef, CFTypeRef, UInt32) -> Void

    private static let ioKit = dlopen("/System/Library/Frameworks/IOKit.framework/IOKit", RTLD_NOW)

    private static func function<T>(_ name: String, as type: T.Type) -> T { unsafeBitCast(dlsym(ioKit, name)!, to: type) }

    private static func method<T>(_ object: NSObject, _ name: String, as type: T.Type) -> (T, Selector) {
        let selector = Selector((name))
        return (unsafeBitCast(object.method(for: selector), to: type), selector)
    }

    private static func call(_ object: NSObject, _ name: String, _ value: AnyObject) {
        let (call, selector) = method(object, name, as: (@convention(c) (NSObject, Selector, AnyObject) -> Void).self)
        call(object, selector, value)
    }

    private static func call(_ object: NSObject, _ name: String, _ value: Int) {
        let (call, selector) = method(object, name, as: (@convention(c) (NSObject, Selector, Int) -> Void).self)
        call(object, selector, value)
    }

    private static func call(_ object: NSObject, _ name: String, _ value: Double) {
        let (call, selector) = method(object, name, as: (@convention(c) (NSObject, Selector, Double) -> Void).self)
        call(object, selector, value)
    }

    private static func call(_ object: NSObject, _ name: String, _ value: Bool) {
        let (call, selector) = method(object, name, as: (@convention(c) (NSObject, Selector, Bool) -> Void).self)
        call(object, selector, value)
    }

    private static func call(_ object: NSObject, _ name: String, _ value: CGPoint, flag: Bool) {
        let (call, selector) = method(object, name, as: (@convention(c) (NSObject, Selector, CGPoint, Bool) -> Void).self)
        call(object, selector, value, flag)
    }

    private static func call(_ object: NSObject, _ name: String, _ value: AnyObject, flag: Bool) {
        let (call, selector) = method(object, name, as: (@convention(c) (NSObject, Selector, AnyObject, Bool) -> Void).self)
        call(object, selector, value, flag)
    }

    /// Touches the middle of `view`, which has to be on screen, for so many seconds.
    static func tap(_ view: UIView, for seconds: Double = 0.06) {
        guard let window = view.window else { return }
        let place = view.convert(CGPoint(x: view.bounds.midX, y: view.bounds.midY), to: window)
        guard let target = window.hitTest(place, with: nil) else { return }
        let touch = UITouch()
        call(touch, "setWindow:", window)
        call(touch, "setTapCount:", 1)
        call(touch, "_setLocationInWindow:resetPrevious:", place, flag: true)
        call(touch, "setView:", target)
        call(touch, "_setIsFirstTouchForView:", true)
        send(touch, .began, at: place)
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds) { send(touch, .ended, at: place) }
    }

    private static func send(_ touch: UITouch, _ phase: UITouch.Phase, at place: CGPoint) {
        call(touch, "setPhase:", phase.rawValue)
        call(touch, "setTimestamp:", ProcessInfo.processInfo.systemUptime)
        let isDown = phase == .began, now = mach_absolute_time()
        // What the digitizer reports: the hand, and in it the finger.
        let hand = function("IOHIDEventCreateDigitizerEvent", as: MakeHand.self)(
            nil, now, 3, 0, 0, 3, 0, 0, 0, 0, 0, 0, false, isDown, 0
        ).takeRetainedValue()
        function("IOHIDEventSetIntegerValue", as: SetInteger.self)(hand, 0xB0019, 1)
        let finger = function("IOHIDEventCreateDigitizerFingerEventWithQuality", as: MakeFinger.self)(
            nil, now, 1, 2, 3, place.x, place.y, 0, 0, 0, 5, 5, 1, 1, 1, isDown, isDown, 0
        ).takeRetainedValue()
        function("IOHIDEventAppendEvent", as: Append.self)(hand, finger, 0)
        call(touch, "_setHidEvent:", hand)
        let event = UIApplication.shared.perform(Selector(("_touchesEvent"))).takeUnretainedValue() as! UIEvent
        event.perform(Selector(("_clearTouches")))
        call(event, "_setHIDEvent:", hand)
        call(event, "_addTouch:forDelayedDelivery:", touch, flag: false)
        UIApplication.shared.sendEvent(event)
    }
}
