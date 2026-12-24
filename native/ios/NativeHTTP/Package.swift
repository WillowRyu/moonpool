// swift-tools-version: 6.2
import PackageDescription

// T43 native services: the HTTP client, the session and the cookies that a mini app
// uses in place of its browser's. The build scripts copy the Public Suffix List into
// Resources before this package is built.
let package = Package(
    name: "MoonpoolNativeHTTP",
    platforms: [.iOS(.v17)],
    products: [
        // Static, so an app links exactly the archive SwiftPM builds.
        .library(name: "MoonpoolNativeHTTP", type: .static, targets: ["MoonpoolNativeHTTP"]),
    ],
    targets: [
        .target(name: "MoonpoolNativeHTTP", resources: [.copy("Resources/moonpool")]),
    ],
    swiftLanguageModes: [.v6]
)
