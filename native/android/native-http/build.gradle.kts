plugins {
    id("com.android.library")
}

android {
    namespace = "org.moonpool.android.http"
    compileSdk = 37
    buildToolsVersion = "36.0.0"

    defaultConfig {
        minSdk = 31
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

androidComponents {
    onVariants { variant ->
        // The Public Suffix List of the cookie profile. iOS has to package the same file.
        variant.sources.assets?.addStaticSourceDirectory("../../shared/assets")
    }
}

dependencies {
    // SPEC §8.5 and §8.6: the HTTP client. Pinned by ADR 0027; it needs compileSdk 37.
    api("com.squareup.okhttp3:okhttp:5.5.1")
}
