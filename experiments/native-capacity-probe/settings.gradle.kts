// The Android app of the capacity probe with the real libraries. It sits here and not in android/, because the
// libraries find the shared bundles from the folder of the root project.
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}

rootProject.name = "MoonpoolCapacity"
include(":android")
for (library in listOf("host-runtime", "native-http", "portal-web", "guest-bridge")) {
    include(":$library")
    project(":$library").projectDir = file("../../native/android/$library")
}
