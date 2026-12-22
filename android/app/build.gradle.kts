import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// The app's version follows BurPi's: __version__ in burpi/__init__.py.
val burpiVersion: String = Regex("""__version__\s*=\s*"([^"]+)"""")
    .find(rootDir.resolve("../burpi/__init__.py").readText())!!
    .groupValues[1]

// 0.4.0-beta.4 -> 40004, 0.4.0-rc.1 -> 40051, 0.4.0 -> 40099: always higher for a newer version.
fun versionCodeOf(version: String): Int {
    val m = Regex("""^(\d+)\.(\d+)\.(\d+)(?:-(beta|rc)\.(\d+))?$""").matchEntire(version)
        ?: error("Can't make an Android versionCode from BurPi version $version")
    val (major, minor, patch, kind, n) = m.destructured
    val pre = when (kind) {
        "beta" -> n.toInt().coerceIn(1, 49)
        "rc" -> 50 + n.toInt().coerceIn(1, 48)
        else -> 99
    }
    return major.toInt() * 1_000_000 + minor.toInt() * 10_000 + patch.toInt() * 100 + pre
}

// Release signing. CI sets these from repository secrets (see docs/android.md). Without them
// the release build is signed with the debug key, which is fine for trying it out but can't
// be updated in place by a build signed with another key.
val keystorePath: String? = System.getenv("BURPI_KEYSTORE")?.takeIf { it.isNotBlank() }

// Which store the build is for: "github" (GitHub releases, Obtainium and F-Droid) or "play"
// (-Pburpi.store=play). Google Play doesn't allow links to payments outside Play, so that build
// hides the donation and "Get BurPi Pro" links. Nothing else differs.
val store: String = (findProperty("burpi.store") as String?) ?: "github"
require(store in setOf("github", "play")) { "burpi.store must be github or play, not $store" }

android {
    namespace = "io.github.demo081286.burpi"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.demo081286.burpi"
        minSdk = 26
        targetSdk = 36
        versionName = burpiVersion
        versionCode = versionCodeOf(burpiVersion)
        buildConfigField("String", "STORE", "\"$store\"")
    }

    buildFeatures {
        buildConfig = true
    }

    // Leave out the encrypted dependency list that only Google can read. F-Droid rejects APKs
    // that carry it, and the app has no dependencies to list.
    dependenciesInfo {
        includeInApk = false
        includeInBundle = false
    }

    signingConfigs {
        if (keystorePath != null) {
            create("release") {
                storeFile = file(keystorePath)
                storePassword = System.getenv("BURPI_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("BURPI_KEY_ALIAS")
                keyPassword = System.getenv("BURPI_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName(if (keystorePath != null) "release" else "debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(JvmTarget.JVM_17)
    }
}

dependencies {
    testImplementation("junit:junit:4.13.2")
}
