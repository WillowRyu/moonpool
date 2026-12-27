plugins {
    id("com.android.library")
}

android {
    namespace = "org.moonpool.android.portal"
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

dependencies {
    // SPEC §8.2: the named WebView Profile API (MULTI_PROFILE).
    implementation("androidx.webkit:webkit:1.14.0")
    // SPEC §8.5: the image client. SPEC §8.2: a registry erases an app's native session together with its store.
    api(project(":native-http"))
}
