import UIKit

/// The same mini app on a screen of its own.
final class ListScreen: UIViewController {
    private let app: CornerApp
    private lazy var list = MiniAppView(app.miniApps, on: self) { [weak self] in self?.leave() }

    init(_ app: CornerApp) {
        self.app = app
        super.init(nibName: nil, bundle: nil)
        title = String(localized: "Shopping list")
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("there is no file with views") }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .card
        list.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(list)
        // Nothing here makes room for the keyboard. WebKit scrolls its page so far that everything can be seen above the keys. With
        // `keyboardLayoutGuide` the page would stay too short on iOS 26 when they have gone.
        let free = view.safeAreaLayoutGuide
        NSLayoutConstraint.activate([
            list.topAnchor.constraint(equalTo: free.topAnchor), list.bottomAnchor.constraint(equalTo: free.bottomAnchor),
            list.leadingAnchor.constraint(equalTo: free.leadingAnchor), list.trailingAnchor.constraint(equalTo: free.trailingAnchor),
        ])
        list.show(app.shop.account)
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        navigationController?.setNavigationBarHidden(false, animated: animated)
    }

    override func viewDidDisappear(_ animated: Bool) {
        super.viewDidDisappear(animated)
        // Nobody comes back to this screen, and iOS can take its time to let it go.
        if isMovingFromParent { list.show(nil) }
    }

    private func leave() {
        if navigationController?.topViewController === self { navigationController?.popViewController(animated: true) }
    }
}
