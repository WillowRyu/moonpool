plugins {
    id("com.android.application") version "9.3.1"
}

android {
    namespace = "com.example.corner"
    // OkHttp 5.5.1, which comes with Moonpool, asks for 37.
    compileSdk = 37
    buildToolsVersion = "36.0.0"

    defaultConfig {
        applicationId = "com.example.corner"
        minSdk = 31
        targetSdk = 36
        versionCode = 1
        versionName = "1.0.0"
    }

    buildFeatures {
        buildConfig = true
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
            // Nobody ships this app, so the key that every developer has is enough.
            signingConfig = signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    sourceSets.named("main") {
        // The mini app goes into the app as it is.
        assets.directories += "../shopping-list/package"
        // What the shop's service has signed its certificate with. Start it once before the first build.
        res.directories += "../shop-service/local/res"
    }
}

dependencies {
    implementation("org.moonpool:guest-bridge")
}
