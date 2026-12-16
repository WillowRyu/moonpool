plugins {
    id("com.android.application")
}

android {
    namespace = "org.moonpool.android.reference"
    compileSdk = 36
    buildToolsVersion = "36.0.0"

    defaultConfig {
        applicationId = "org.moonpool.android.reference"
        minSdk = 31
        targetSdk = 36
        versionCode = 1
        versionName = "0.0.1-t36"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    implementation(project(":host-runtime"))
}
