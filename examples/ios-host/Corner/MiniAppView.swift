import MoonpoolGuestBridge
import MoonpoolHostRuntime
import MoonpoolPortalWeb
import UIKit

/// A place on a screen for the shopping list. It opens the mini app once somebody sees it, and tells it when nobody does. While there
/// is no mini app to see, it says so in the app's own words.
final class MiniAppView: UIView {
    /// What iOS takes away when it needs the memory. The list comes back with the user, once for each return.
    private static let takenAway: Set<Refusal> = [.evicted, .rendererGone]

    /// The library cannot tell who has written into the store of the mini app, or has lost it. Opening it again never helps.
    /// Deleting everything does, and only the user can say that it may go.
    private static let refusedForGood: Set<Refusal> = [.unverifiedStore, .storeMissing, .storeIneligible, .bindingConflict, .cookiesPresent]

    private(set) weak var screen: UIViewController?
    private let miniApps: MiniApps
    private let onDone: (() -> Void)?
    private var account: Account?
    private var portal: BridgedPortal?
    private var opening: Task<Void, Never>?

    /// Why there is no mini app here. Nil while it is there, or on its way.
    private var missing: Refusal?

    /// Whether the user can see this place. UIKit takes the views of a screen out of the window while another one covers it. When the
    /// app goes to the background they stay there.
    private(set) var seen = false {
        didSet {
            guard seen != oldValue else { return }
            if portal != nil {
                tellWhetherSeen()
            } else if !seen {
                // It opens when somebody sees it.
                callOff()
            } else if missing.map(Self.takenAway.contains) ?? true, opening == nil {
                open()
            }
        }
    }

    /// - Parameter onDone: what happens if the mini app asks to be closed. Without it the mini app cannot ask.
    init(_ miniApps: MiniApps, on screen: UIViewController, onDone: (() -> Void)? = nil) {
        self.miniApps = miniApps
        self.screen = screen
        self.onDone = onDone
        super.init(frame: .zero)
        backgroundColor = .card
        miniApps.add(self)
        // This app has one window only.
        for (name, method) in [(UIScene.didEnterBackgroundNotification, #selector(appLeaves)), (UIScene.willEnterForegroundNotification, #selector(appReturns))] {
            NotificationCenter.default.addObserver(self, selector: method, name: name, object: nil)
        }
        registerForTraitChanges([UITraitUserInterfaceStyle.self]) { (place: Self, _: UITraitCollection) in
            place.portal?.notifyEnvironment(colorScheme: place.traitCollection.colors)
        }
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("there is no file with views") }

    override func didMoveToWindow() {
        super.didMoveToWindow()
        seen = [.foregroundActive, .foregroundInactive].contains(window?.windowScene?.activationState)
    }

    @objc private func appLeaves() { seen = false }

    @objc private func appReturns() { seen = window != nil }

    /// Shows the list of `next`. What is open for somebody else ends first. With nil nothing is left.
    func show(_ next: Account?) {
        guard next != account else { return }
        account = next
        missing = nil
        callOff()
        if let portal {
            portal.close()
            portal.portal.removeFromSuperview()
            self.portal = nil
            // This one may have stored something after another place has read the list. The page reads it at each return.
            for place in miniApps.places where place.seen { place.tellWhetherSeen() }
        }
        if seen { open() } else { drawNotice() }
    }

    /// Everything that was stored has been deleted. So whatever has kept the list from opening can work now.
    func startAnew() {
        guard missing != nil else { return }
        missing = nil
        if seen { open() } else { drawNotice() }
    }

    func shows(_ other: Portal) -> Bool { portal?.portal === other }

    /// The Portal has ended, and nobody here has closed it.
    func ended(_ refusal: Refusal) {
        portal?.portal.removeFromSuperview()
        portal = nil
        failed(refusal)
    }

    private func tellWhetherSeen() { portal?.notifyLifecycle(seen ? .resumed : .paused) }

    private func callOff() {
        opening?.cancel()
        opening = nil
    }

    private func open() {
        guard let account else { return drawNotice() }
        missing = nil
        drawNotice()
        var closes: CloseRequestHandler?
        if let onDone {
            closes = { [weak self] asking, _ in if self?.shows(asking) == true { onDone() } }
        }
        let answer = miniApps.open(for: account, traitCollection, onDone: closes)
        opening = Task { [weak self] in
            let result = await withTaskCancellationHandler { await answer.value } onCancel: { answer.cancel() }
            guard let self, !Task.isCancelled else {
                // It is for somebody who has signed out, or for a screen that is gone.
                if case .success(let late) = result { late.close() }
                return
            }
            opening = nil
            switch result {
            case .success(let opened): put(opened)
            case .failure(let refusal): failed(refusal)
            }
        }
    }

    private func put(_ opened: BridgedPortal) {
        portal = opened
        clear()
        fill(with: opened.portal)
        // The colors may have changed since the opening began.
        opened.notifyEnvironment(colorScheme: traitCollection.colors)
    }

    /// Nothing opens again while the user looks at it: a mini app that fails can fail each time.
    private func failed(_ refusal: Refusal) {
        missing = refusal
        drawNotice()
    }

    // MARK: - The app's own words

    private func drawNotice() {
        clear()
        guard account != nil else { return }
        let forGood = missing.map(Self.refusedForGood.contains) ?? false
        let text = UILabel()
        text.font = .preferredFont(forTextStyle: .body)
        text.adjustsFontForContentSizeCategory = true
        text.textAlignment = .center
        text.numberOfLines = 0
        text.text = missing == nil ? String(localized: "Your list is opening…")
            : forGood ? String(localized: "Your list cannot be opened on this device any more.")
            : String(localized: "Your list is not there right now.")
        let notice = UIStackView(arrangedSubviews: [text])
        notice.axis = .vertical
        notice.spacing = 8
        if missing != nil {
            let button = UIButton(configuration: .plain(), primaryAction: UIAction(
                title: forGood ? String(localized: "Delete it and start anew") : String(localized: "Open again")
            ) { [weak self] _ in if forGood { self?.askToStartAnew() } else { self?.open() } })
            notice.addArrangedSubview(button)
        }
        notice.translatesAutoresizingMaskIntoConstraints = false
        addSubview(notice)
        NSLayoutConstraint.activate([
            notice.centerYAnchor.constraint(equalTo: centerYAnchor),
            notice.leadingAnchor.constraint(equalTo: leadingAnchor, constant: 16),
            notice.trailingAnchor.constraint(equalTo: trailingAnchor, constant: -16),
        ])
    }

    private func askToStartAnew() {
        let question = UIAlertController(
            title: nil, message: String(localized: "Delete every shopping list on this device, also those of other people who have signed in here?"),
            preferredStyle: .alert
        )
        question.addAction(UIAlertAction(title: String(localized: "Cancel"), style: .cancel))
        question.addAction(UIAlertAction(title: String(localized: "Delete"), style: .destructive) { [weak self] _ in
            Task { await self?.miniApps.startAnew() }
        })
        screen?.present(question, animated: true)
    }

    private func clear() {
        for view in subviews { view.removeFromSuperview() }
    }
}

extension UIView {
    /// Adds `content` so that it takes all the room.
    func fill(with content: UIView) {
        content.translatesAutoresizingMaskIntoConstraints = false
        addSubview(content)
        NSLayoutConstraint.activate([
            content.topAnchor.constraint(equalTo: topAnchor), content.bottomAnchor.constraint(equalTo: bottomAnchor),
            content.leadingAnchor.constraint(equalTo: leadingAnchor), content.trailingAnchor.constraint(equalTo: trailingAnchor),
        ])
    }
}
