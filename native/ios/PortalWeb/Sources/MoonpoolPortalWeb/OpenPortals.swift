import UIKit

/// The open Portals of this process, those of all mini apps together (ADR 0060).
///
/// Each of them costs memory, also when nobody sees it. So at most `limit` stay open, unless more are visible: opening
/// one more ends the one that has been hidden longest, as `Refusal.evicted`. A memory warning of the system ends every
/// hidden one. If none is visible, the one that was seen last stays, because an app that goes to the background hides
/// that one too. A visible Portal never ends for another, and opening never fails for the number.
///
/// The host says with `Portal.setShown` what is hidden. Without that nothing counts as hidden and nothing ends here.
@MainActor
public enum OpenPortals {
    /// For the whole process. A smaller number takes effect at once.
    public static var limit = 3 {
        didSet {
            precondition(limit >= 1, "one Portal at least can be open")
            makeRoom()
        }
    }

    /// The host may let go of a Portal without closing it, so nothing here keeps one alive.
    private final class Place {
        weak var portal: Portal?
        var isHidden = false

        /// Set while it waits for its document to know that it is hidden: the one attempt that may end it.
        var leaving: Attempt?

        init(_ portal: Portal) { self.portal = portal }
    }

    private final class Attempt {}

    /// Among those that are hidden, the one that has been hidden longest comes first.
    private static var open: [Place] = []
    private static var warnings: (any NSObjectProtocol)?
    private static let longestWait = Duration.seconds(1)

    static func opened(_ portal: Portal) {
        if warnings == nil {
            warnings = NotificationCenter.default.addObserver(
                forName: UIApplication.didReceiveMemoryWarningNotification, object: nil, queue: .main
            ) { _ in MainActor.assumeIsolated { warned() } }
        }
        open.append(Place(portal))
        makeRoom()
    }

    static func shown(_ portal: Portal, _ shown: Bool) {
        guard let index = open.firstIndex(where: { $0.portal === portal }) else { return }
        let place = open[index]
        if shown {
            place.isHidden = false
            place.leaving = nil
        } else if !place.isHidden {
            place.isHidden = true
            open.append(open.remove(at: index))
        }
        makeRoom()
    }

    static func ended(_ portal: Portal) { open.removeAll { $0.portal === portal } }

    private static func makeRoom() {
        open.removeAll { $0.portal == nil }
        while open.count(where: { $0.leaving == nil }) > limit {
            guard let longest = open.first(where: { $0.isHidden && $0.leaving == nil }) else { return }
            leave(longest)
        }
    }

    private static func warned() {
        open.removeAll { $0.portal == nil }
        let seenLast = open.allSatisfy(\.isHidden) ? open.last : nil
        for place in open where place.isHidden && place !== seenLast && place.leaving == nil { leave(place) }
    }

    /// SPEC §4.9: a planned end. The host hears of it later and never while it opens or hides a Portal.
    private static func leave(_ place: Place) {
        let attempt = Attempt()
        place.leaving = attempt
        let end = { @MainActor in
            if place.leaving === attempt { place.portal?.fail(.evicted) }
        }
        place.portal?.tellHidden { Task { end() } }
        // The mini app may keep its runtime busy, and then it does not hear of its end.
        Task {
            try? await Task.sleep(for: longestWait)
            end()
        }
    }
}
