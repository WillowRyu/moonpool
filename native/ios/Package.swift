// swift-tools-version: 6.2
import PackageDescription

// T37 reference host runtime. build.py generates the script digests and copies
// the shared host bundle into Resources before this package is built. Tools 6.2
// is the first release that accepts the `weak let` declarations used here.
let package = Package(
    name: "MoonpoolHostRuntime",
    platforms: [.iOS(.v17)],
    products: [
        // Static, so the reference app links exactly the archive SwiftPM builds.
        .library(name: "MoonpoolHostRuntime", type: .static, targets: ["MoonpoolHostRuntime"]),
    ],
    targets: [
        .target(name: "MoonpoolHostRuntime", resources: [.copy("Resources/moonpool")]),
    ],
    swiftLanguageModes: [.v6]
)
