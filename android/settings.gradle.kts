// The Android client of the dashboard: a WebView that shows the web interface served by the
// PC's API on the local network. The project is independent of the Python part of the repo.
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

rootProject.name = "usb-dashboard-android"
include(":app")
