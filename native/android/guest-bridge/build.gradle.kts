import java.security.MessageDigest

plugins {
    id("com.android.library")
}

// The shared client bundle. Build it first with `pnpm run build:native`.
val clientBundle: RegularFile =
    rootProject.layout.projectDirectory.file("../../native-runtime/dist/client/client.js")
val guestAdapter: RegularFile = layout.projectDirectory.file("src/main/assets/moonpool/guest-adapter.js")

fun sha256(file: File): String {
    require(file.isFile) {
        "$file is missing. Run `pnpm run build:native` from the workspace root first."
    }
    return MessageDigest.getInstance("SHA-256").digest(file.readBytes())
        .joinToString("") { "%02x".format(it) }
}

/** Packages the exact shared bundle as the library asset `moonpool/client.js`. */
abstract class PackageClientBundle : DefaultTask() {
    @get:InputFile
    abstract val bundle: RegularFileProperty

    @get:OutputDirectory
    abstract val outputDirectory: DirectoryProperty

    @TaskAction
    fun copyBundle() {
        val target = outputDirectory.get().dir("moonpool").asFile
        target.deleteRecursively()
        target.mkdirs()
        bundle.get().asFile.copyTo(target.resolve("client.js"))
    }
}

val packageClientBundle = tasks.register<PackageClientBundle>("packageMoonpoolClientBundle") {
    bundle.set(clientBundle)
}

android {
    namespace = "org.moonpool.android.guest"
    compileSdk = 37
    buildToolsVersion = "36.0.0"

    defaultConfig {
        minSdk = 31
        // G01: the bridge refuses packaged scripts whose bytes differ from these.
        buildConfigField("String", "CLIENT_BUNDLE_SHA256", "\"${sha256(clientBundle.asFile)}\"")
        buildConfigField("String", "GUEST_ADAPTER_SHA256", "\"${sha256(guestAdapter.asFile)}\"")
    }

    buildFeatures {
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

androidComponents {
    onVariants { variant ->
        variant.sources.assets?.addGeneratedSourceDirectory(
            packageClientBundle,
            PackageClientBundle::outputDirectory,
        )
    }
}

dependencies {
    // A host uses the three libraries together.
    api(project(":host-runtime"))
    api(project(":portal-web"))
    // SPEC §6.5: the native service. The bridge offers it to mini apps, and the host app has no part in it.
    implementation(project(":native-http"))
    // SPEC §3.1: WebMessageListener, and the start script that takes its object off the page.
    implementation("androidx.webkit:webkit:1.14.0")
}
