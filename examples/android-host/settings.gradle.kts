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

rootProject.name = "Corner"

// Nothing of Moonpool is published yet, so the libraries are built from the same checkout.
includeBuild("../../native/android") {
    dependencySubstitution {
        substitute(module("org.moonpool:guest-bridge")).using(project(":guest-bridge"))
    }
}
