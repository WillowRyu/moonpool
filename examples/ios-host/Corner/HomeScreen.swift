import UIKit

/// The first screen of the app, with the shopping list as one of its parts.
final class HomeScreen: UIViewController {
    private let app: CornerApp
    private lazy var list = MiniAppView(app.miniApps, on: self)
    private let scroll = UIScrollView()
    private let content = UIStackView()
    private let points = UILabel()
    private var rows: [UIStackView] = []
    private var question: Task<Void, Never>?

    private lazy var height = list.heightAnchor.constraint(equalToConstant: 0)

    init(_ app: CornerApp) {
        self.app = app
        super.init(nibName: nil, bundle: nil)
        title = "Corner"
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("there is no file with views") }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .paper
        points.font = .preferredFont(forTextStyle: .body)
        points.adjustsFontForContentSizeCategory = true
        content.axis = .vertical
        content.spacing = 12
        content.isLayoutMarginsRelativeArrangement = true
        content.directionalLayoutMargins = NSDirectionalEdgeInsets(top: 16, leading: 16, bottom: 16, trailing: 16)
        content.translatesAutoresizingMaskIntoConstraints = false
        scroll.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(scroll)
        scroll.addSubview(content)
        let free = view.safeAreaLayoutGuide
        NSLayoutConstraint.activate([
            scroll.topAnchor.constraint(equalTo: free.topAnchor), scroll.bottomAnchor.constraint(equalTo: free.bottomAnchor),
            scroll.leadingAnchor.constraint(equalTo: free.leadingAnchor), scroll.trailingAnchor.constraint(equalTo: free.trailingAnchor),
            content.topAnchor.constraint(equalTo: scroll.contentLayoutGuide.topAnchor),
            content.bottomAnchor.constraint(equalTo: scroll.contentLayoutGuide.bottomAnchor),
            content.leadingAnchor.constraint(equalTo: scroll.contentLayoutGuide.leadingAnchor),
            content.trailingAnchor.constraint(equalTo: scroll.contentLayoutGuide.trailingAnchor),
            content.widthAnchor.constraint(equalTo: scroll.frameLayoutGuide.widthAnchor),
            height,
        ])
        registerForTraitChanges([UITraitPreferredContentSizeCategory.self]) { (screen: Self, _: UITraitCollection) in
            for row in screen.rows { screen.turn(row) }
            screen.view.setNeedsLayout()
        }
        NotificationCenter.default.addObserver(self, selector: #selector(askForPoints), name: UIScene.willEnterForegroundNotification, object: nil)
        NotificationCenter.default.addObserver(self, selector: #selector(makeRoom), name: UIResponder.keyboardWillChangeFrameNotification, object: nil)
        showAccount()
    }

    /// WebKit moves its page, so that the user sees the field that they type into. But it does not move a screen around the page, and
    /// the keyboard can cover the whole card. The mini app is the only part of this screen that has a field.
    @objc private func makeRoom(_ note: Notification) {
        var covered: CGFloat = 0
        if let window = view.window, let keys = note.userInfo?[UIResponder.keyboardFrameEndUserInfoKey] as? CGRect {
            let under = scroll.bounds.intersection(scroll.convert(keys, from: window.screen.coordinateSpace))
            covered = under.isNull ? 0 : under.height
        }
        scroll.contentInset.bottom = covered
        scroll.verticalScrollIndicatorInsets.bottom = covered
        guard covered > 0 else { return }
        var place = list.convert(list.bounds, to: scroll)
        place.size.height = min(place.height, scroll.bounds.height - covered)
        // At once. WebKit looks right after this which part of the page can be seen.
        scroll.scrollRectToVisible(place, animated: false)
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        navigationController?.setNavigationBarHidden(true, animated: animated)
        askForPoints()
    }

    /// The card has room for three things, so it grows with the letters. But some of this screen is always next to it: a page can keep
    /// every touch for itself, and the user must be able to scroll past it.
    override func viewWillLayoutSubviews() {
        super.viewWillLayoutSubviews()
        height.constant = min(UIFontMetrics(forTextStyle: .body).scaledValue(for: 256, compatibleWith: traitCollection), 0.6 * view.bounds.height)
    }

    /// Shows whoever is there, or that nobody is.
    func showAccount() {
        points.text = nil
        draw()
        list.show(app.shop.account)
    }

    /// The app's own part. It is there whatever becomes of the mini app.
    private func draw() {
        for part in content.arrangedSubviews { part.removeFromSuperview() }
        rows = []
        let name = UILabel()
        name.text = "Corner"
        name.font = .preferredFont(forTextStyle: .largeTitle)
        name.adjustsFontForContentSizeCategory = true
        name.accessibilityTraits.insert(.header)
        guard let account = app.shop.account else {
            let invitation = UILabel()
            invitation.text = String(localized: "Sign in to see your points and your shopping list.")
            invitation.font = .preferredFont(forTextStyle: .body)
            invitation.adjustsFontForContentSizeCategory = true
            invitation.numberOfLines = 0
            let buttons = [(String(localized: "Sign in as Mina"), "mina"), (String(localized: "Sign in as Ben"), "ben")].map { title, user in
                UIButton(configuration: .filled(), primaryAction: UIAction(title: title) { [weak self] _ in self?.signIn(user) })
            }
            for part in [name, invitation] + buttons { content.addArrangedSubview(part) }
            return
        }
        let menu = UIButton(configuration: .plain())
        menu.setTitle(account.name, for: .normal)
        menu.showsMenuAsPrimaryAction = true
        menu.menu = UIMenu(children: [
            UIAction(title: String(localized: "Sign out")) { [weak self] _ in self?.app.signOut() },
            UIAction(title: String(localized: "Delete my list"), attributes: .destructive) { [weak self] _ in self?.askToDelete() },
        ])
        menu.setContentHuggingPriority(.required, for: .horizontal)
        let title = UILabel()
        title.text = String(localized: "Shopping list")
        title.font = .preferredFont(forTextStyle: .subheadline)
        title.adjustsFontForContentSizeCategory = true
        let open = UIButton(configuration: .plain(), primaryAction: UIAction(title: String(localized: "Open")) { [weak self] _ in self?.openList() })
        open.accessibilityLabel = String(localized: "Open the shopping list")
        open.setContentHuggingPriority(.required, for: .horizontal)
        let bar = row(title, open)
        bar.isLayoutMarginsRelativeArrangement = true
        bar.directionalLayoutMargins = NSDirectionalEdgeInsets(top: 4, leading: 16, bottom: 0, trailing: 4)
        let card = UIStackView(arrangedSubviews: [bar, list])
        card.axis = .vertical
        card.backgroundColor = .card
        card.layer.cornerRadius = 12
        card.clipsToBounds = true
        for part in [row(name, menu), points, card] { content.addArrangedSubview(part) }
    }

    /// When the app starts, iOS says both that this screen appears and that the app comes to the front. The last question counts.
    @objc private func askForPoints() {
        question?.cancel()
        question = Task {
            if let known = await app.shop.points() { points.text = String(localized: "\(known) points") }
        }
    }

    /// Two things next to each other, or one below the other if the user needs large letters.
    private func row(_ parts: UIView...) -> UIStackView {
        let row = UIStackView(arrangedSubviews: parts)
        rows.append(row)
        turn(row)
        return row
    }

    private func turn(_ row: UIStackView) {
        let large = traitCollection.preferredContentSizeCategory.isAccessibilityCategory
        row.axis = large ? .vertical : .horizontal
        row.alignment = large ? .leading : .fill
    }

    private func openList() {
        // Two quick taps are still one wish.
        if navigationController?.topViewController === self { navigationController?.pushViewController(ListScreen(app), animated: true) }
    }

    private func signIn(_ user: String) {
        Task {
            guard let worked = await app.shop.signIn(user) else { return }
            guard worked else { return say(String(localized: "The shop does not answer. Try again later.")) }
            showAccount()
            askForPoints()
        }
    }

    private func askToDelete() {
        let question = UIAlertController(
            title: nil, message: String(localized: "Delete your shopping list from this device and sign out?"), preferredStyle: .alert)
        question.addAction(UIAlertAction(title: String(localized: "Cancel"), style: .cancel))
        question.addAction(UIAlertAction(title: String(localized: "Delete"), style: .destructive) { [weak self] _ in self?.delete() })
        present(question, animated: true)
    }

    /// The user hears that it is done only when it is. Somebody else can have signed in by then, and stays.
    private func delete() {
        guard let account = app.shop.account else { return }
        Task {
            let done = await app.miniApps.erase(account)
            if done, account == app.shop.account { app.signOut() }
            say(done ? String(localized: "Your list is deleted.") : String(localized: "Not everything could be deleted. Try again later."))
        }
    }

    private func say(_ text: String) {
        let note = UIAlertController(title: nil, message: text, preferredStyle: .alert)
        note.addAction(UIAlertAction(title: String(localized: "OK"), style: .default))
        present(note, animated: true)
    }
}
