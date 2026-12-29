plugins {
    id("com.android.application")
}

android {
    namespace = "org.moonpool.android.capacity"
    compileSdk = 37
    buildToolsVersion = "36.0.0"

    defaultConfig {
        applicationId = "org.moonpool.android.capacity"
        minSdk = 31
        targetSdk = 36
        versionCode = 1
        versionName = "0.0.1-t53"
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
            // Only the owned emulator installs it.
            signingConfig = signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    // The mini apps, which build_android.py writes.
    sourceSets.named("main") { assets.directories += "../build/packages" }
}

dependencies {
    implementation(project(":guest-bridge"))
}
