// swift-tools-version: 6.2
import PackageDescription

// T41 guest bridge: gives each Portal its own private host runtime and an
// authenticated channel to its guest documents. build_t41.py generates the script
// digests and copies the shared client bundle into Resources before this package
// is built.
let package = Package(
    name: "MoonpoolGuestBridge",
    platforms: [.iOS(.v17)],
    products: [
        // Static, so the bridge app links exactly the archive SwiftPM builds.
        .library(name: "MoonpoolGuestBridge", type: .static, targets: ["MoonpoolGuestBridge"]),
    ],
    dependencies: [
        .package(name: "MoonpoolHostRuntime", path: ".."),
        .package(name: "MoonpoolNativeHTTP", path: "../NativeHTTP"),
        .package(name: "MoonpoolPortalWeb", path: "../PortalWeb"),
    ],
    targets: [
        .target(
            name: "MoonpoolGuestBridge",
            dependencies: [
                .product(name: "MoonpoolHostRuntime", package: "MoonpoolHostRuntime"),
                .product(name: "MoonpoolNativeHTTP", package: "MoonpoolNativeHTTP"),
                .product(name: "MoonpoolPortalWeb", package: "MoonpoolPortalWeb"),
            ],
            resources: [.copy("Resources/moonpool")]
        ),
    ],
    swiftLanguageModes: [.v6]
)
