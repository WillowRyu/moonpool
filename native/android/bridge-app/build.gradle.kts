plugins {
    id("com.android.application")
}

android {
    namespace = "org.moonpool.android.bridge"
    compileSdk = 37
    buildToolsVersion = "36.0.0"

    defaultConfig {
        applicationId = "org.moonpool.android.bridge"
        minSdk = 31
        targetSdk = 36
        versionCode = 1
        versionName = "0.0.1-t40"
    }

    buildTypes {
        release {
            // T51: what a host app ships. R8 removes and renames code, also that of the Moonpool libraries.
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "names-for-tests.pro")
            // Only the owned emulator installs it.
            signingConfig = signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    sourceSets.named("main") {
        // The vectors of T36 and T34, shared rather than copied, and what build_t40.py
        // writes: the cases of the cookie profile and the CA of the T42 fixture.
        assets.directories += listOf(
            "../reference-app/src/main/assets",
            "../../../packages/protocol/test/fixtures",
            "build/t42/assets",
        )
        res.directories += "build/t42/res"
    }
}

dependencies {
    implementation(project(":guest-bridge"))
    implementation(project(":native-http"))
    implementation("androidx.webkit:webkit:1.14.0")
}
