// swift-tools-version: 6.2
import PackageDescription

// T39 reference Portal library: the iOS package loader, each app's store
// binding and the guest WebView. It does not depend on the host runtime; T41
// connects the two. Its image client has the settings of the native services (T43).
let package = Package(
    name: "MoonpoolPortalWeb",
    platforms: [.iOS(.v17)],
    products: [
        // Static, so the loader app links exactly the archive SwiftPM builds.
        .library(name: "MoonpoolPortalWeb", type: .static, targets: ["MoonpoolPortalWeb"]),
    ],
    dependencies: [.package(name: "MoonpoolNativeHTTP", path: "../NativeHTTP")],
    targets: [
        .target(
            name: "MoonpoolPortalWeb",
            dependencies: [.product(name: "MoonpoolNativeHTTP", package: "MoonpoolNativeHTTP")]
        ),
    ],
    swiftLanguageModes: [.v6]
)
