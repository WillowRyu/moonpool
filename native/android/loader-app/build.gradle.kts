plugins {
    id("com.android.application")
}

android {
    namespace = "org.moonpool.android.loader"
    compileSdk = 36
    buildToolsVersion = "36.0.0"

    defaultConfig {
        applicationId = "org.moonpool.android.loader"
        minSdk = 31
        targetSdk = 36
        versionCode = 1
        versionName = "0.0.1-t38"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    implementation(project(":portal-web"))
    implementation("androidx.webkit:webkit:1.14.0")
}
