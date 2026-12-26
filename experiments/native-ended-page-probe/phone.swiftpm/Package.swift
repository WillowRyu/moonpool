// swift-tools-version: 6.0
import AppleProductTypes
import PackageDescription

// The probe's app for an iPhone. `run_phone.py` builds, signs and starts it. The team comes from the command line.
let package = Package(
    name: "MoonpoolPhone",
    platforms: [.iOS("17.0")],
    products: [
        .iOSApplication(
            name: "MoonpoolPhone",
            targets: ["MoonpoolPhone"],
            bundleIdentifier: "org.moonpool.ios.phoneprobe",
            displayVersion: "1.0",
            bundleVersion: "1",
            supportedDeviceFamilies: [.phone],
            supportedInterfaceOrientations: [.portrait]
        ),
    ],
    dependencies: [.package(name: "MoonpoolPortalWeb", path: "../../../native/ios/PortalWeb")],
    targets: [
        .executableTarget(
            name: "MoonpoolPhone",
            dependencies: [.product(name: "MoonpoolPortalWeb", package: "MoonpoolPortalWeb")],
            path: ".",
            exclude: ["Package.swift"],
            sources: ["Phone.swift"],
            resources: [.copy("Resources/page.html")]
        ),
    ],
    swiftLanguageModes: [.v6]
)
