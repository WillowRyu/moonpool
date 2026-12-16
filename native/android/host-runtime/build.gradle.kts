import java.security.MessageDigest

plugins {
    id("com.android.library")
}

// The shared T35 host bundle. Build it first with `pnpm run build:native`.
val hostBundle: RegularFile =
    rootProject.layout.projectDirectory.file("../../native-runtime/dist/host/host.js")
val hostAdapter: RegularFile = layout.projectDirectory.file("src/main/assets/moonpool/host-adapter.js")

fun sha256(file: File): String {
    require(file.isFile) {
        "$file is missing. Run `pnpm run build:native` from the workspace root first."
    }
    return MessageDigest.getInstance("SHA-256").digest(file.readBytes())
        .joinToString("") { "%02x".format(it) }
}

/** Packages the exact shared bundle as the library asset `moonpool/host.js`. */
abstract class PackageHostBundle : DefaultTask() {
    @get:InputFile
    abstract val bundle: RegularFileProperty

    @get:OutputDirectory
    abstract val outputDirectory: DirectoryProperty

    @TaskAction
    fun copyBundle() {
        val target = outputDirectory.get().dir("moonpool").asFile
        target.deleteRecursively()
        target.mkdirs()
        bundle.get().asFile.copyTo(target.resolve("host.js"))
    }
}

val packageHostBundle = tasks.register<PackageHostBundle>("packageMoonpoolHostBundle") {
    bundle.set(hostBundle)
}

android {
    namespace = "org.moonpool.android.host"
    compileSdk = 36
    buildToolsVersion = "36.0.0"

    defaultConfig {
        minSdk = 31
        // A01: the runtime refuses packaged scripts whose bytes differ from these.
        buildConfigField("String", "HOST_BUNDLE_SHA256", "\"${sha256(hostBundle.asFile)}\"")
        buildConfigField("String", "HOST_ADAPTER_SHA256", "\"${sha256(hostAdapter.asFile)}\"")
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
            packageHostBundle,
            PackageHostBundle::outputDirectory,
        )
    }
}

dependencies {
    implementation("androidx.javascriptengine:javascriptengine:1.1.1")
}
