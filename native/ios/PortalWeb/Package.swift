// swift-tools-version: 6.2
import PackageDescription

// T39 reference Portal library: the iOS package loader, each app's store
// binding and the guest WebView. It does not depend on the host runtime; T41
// connects the two.
let package = Package(
    name: "MoonpoolPortalWeb",
    platforms: [.iOS(.v17)],
    products: [
        // Static, so the loader app links exactly the archive SwiftPM builds.
        .library(name: "MoonpoolPortalWeb", type: .static, targets: ["MoonpoolPortalWeb"]),
    ],
    targets: [.target(name: "MoonpoolPortalWeb")],
    swiftLanguageModes: [.v6]
)
