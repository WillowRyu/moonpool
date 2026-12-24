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

rootProject.name = "MoonpoolAndroid"
include(
    ":host-runtime", ":reference-app", ":native-http", ":portal-web", ":loader-app", ":guest-bridge", ":bridge-app",
)
