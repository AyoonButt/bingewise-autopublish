import org.jetbrains.compose.desktop.application.dsl.TargetFormat
import org.jetbrains.kotlin.gradle.ExperimentalWasmDsl
import org.jetbrains.kotlin.gradle.targets.js.webpack.KotlinWebpackConfig.DevServer.Proxy
import java.util.Properties

plugins {
    alias(libs.plugins.kotlin.multiplatform)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.compose.multiplatform)
    alias(libs.plugins.kotlin.serialization)
}

kotlin {
    @OptIn(ExperimentalWasmDsl::class)
    wasmJs {
        outputModuleName.set("marketing-studio")
        browser {
            commonWebpackConfig {
                outputFileName = "marketing-studio.js"
            }
        }
        binaries.executable()
    }

    sourceSets {
        commonMain.dependencies {
            implementation(compose.runtime)
            implementation(compose.foundation)
            implementation(compose.material3)
            implementation(compose.ui)
            implementation(compose.components.resources)
            implementation(libs.kotlinx.coroutines.core)
            implementation(libs.kotlinx.serialization.json)
            implementation(libs.ktor.client.core)
            implementation(libs.ktor.client.logging)
            implementation(libs.ktor.client.content.negotiation)
            implementation(libs.ktor.serialization.kotlinx.json)
            implementation(libs.coil.compose)
        }
        val commonMain by getting {
            kotlin.srcDir(layout.buildDirectory.dir("generated/source/bluesky/commonMain/kotlin"))
        }
        val wasmJsMain by getting {
            dependencies {
                implementation(libs.ktor.client.js)
                implementation(libs.coil.network.ktor3)
            }
        }
        val wasmJsTest by getting {
            dependencies {
                implementation(libs.kotlin.test)
                implementation(libs.kotlinx.coroutines.core)
                implementation(libs.kotlinx.coroutines.test)
                implementation(libs.ktor.client.core)
                implementation(libs.ktor.client.js)
                implementation(libs.ktor.client.content.negotiation)
                implementation(libs.ktor.serialization.kotlinx.json)
            }
        }
    }
}

val generateBlueskySecrets = tasks.register("generateBlueskySecrets") {
    val outputDir = layout.buildDirectory.dir("generated/source/bluesky/commonMain/kotlin")
    val localProperties = rootProject.file("local.properties")
    if (localProperties.isFile) {
        inputs.file(localProperties)
    }
    outputs.dir(outputDir)
    doLast {
        val properties = Properties()
        if (localProperties.isFile) {
            localProperties.inputStream().use(properties::load)
        }
        val handle = properties.getProperty("bluesky.handle", "")
        val appPassword = properties.getProperty("bluesky.appPassword", "")
        val tasteDiveKey = properties.getProperty("tastedive.apiKey", "")
        val tmdbKey = properties.getProperty("tmdb.apiKey", "")
        val bufferKey = properties.getProperty("buffer.apiKey", "")
        val cloudinaryCloud = properties.getProperty("cloudinary.cloudName", "")
        val cloudinaryKey = properties.getProperty("cloudinary.apiKey", "")
        val cloudinarySecret = properties.getProperty("cloudinary.apiSecret", "")
        val output = outputDir.get().asFile.resolve("com/bingewise/mkt/local/config/BuildSecrets.kt")
        output.parentFile.mkdirs()
        output.writeText(
            """package com.bingewise.mkt.local.config

internal object BuildSecrets {
    const val BLUESKY_HANDLE = ${handle.quoteKotlin()}
    const val BLUESKY_APP_PASSWORD = ${appPassword.quoteKotlin()}
    const val TASTEDIVE_API_KEY = ${tasteDiveKey.quoteKotlin()}
    const val TMDB_API_KEY = ${tmdbKey.quoteKotlin()}
    const val BUFFER_API_KEY = ${bufferKey.quoteKotlin()}
    const val CLOUDINARY_CLOUD_NAME = ${cloudinaryCloud.quoteKotlin()}
    const val CLOUDINARY_API_KEY = ${cloudinaryKey.quoteKotlin()}
    const val CLOUDINARY_API_SECRET = ${cloudinarySecret.quoteKotlin()}
}
"""
        )
    }
}

tasks.matching { it.name.startsWith("compileKotlin") }.configureEach {
    dependsOn(generateBlueskySecrets)
}

fun String.quoteKotlin(): String = "\"" + replace("\\", "\\\\").replace("\"", "\\\"") + "\""

// Kotlin/Wasm emits the bodies of @JsFun functions into *.import-object.mjs. The binaryen
// "Optimize" task and the compile-sync task that stages its output into build/wasm/packages
// both report UP-TO-DATE when only that JavaScript changed. Everything downstream (webpack,
// the dist copy) then stays up-to-date too, so the browser and the Tauri app silently keep
// running the previous JavaScript and Kotlin edits appear to have no effect. Staging the
// output is a cheap copy, so it runs every build; the binaryen step gets the interop files
// declared as explicit inputs so it still only reruns when they really changed.
tasks.matching { it.name.endsWith("ExecutableCompileSync") }.configureEach {
    outputs.upToDateWhen { false }
    outputs.doNotCacheIf("Kotlin/Wasm interop JS is not part of the up-to-date fingerprint") { true }
}

// The binaryen step copies the same JavaScript into its optimized/ output, so it needs the
// interop files as explicit inputs to notice a change that leaves the .wasm untouched.
tasks.matching { it.name.endsWith("ExecutableKotlinWasmJsOptimize") }.configureEach {
    inputs.files(
        fileTree(layout.buildDirectory.dir("compileSync/wasmJs/main/productionExecutable/kotlin")) {
            include("**/*.mjs", "**/*.js")
        }
    ).withPathSensitivity(org.gradle.api.tasks.PathSensitivity.RELATIVE)
}

tasks.named<org.jetbrains.kotlin.gradle.targets.js.webpack.KotlinWebpack>("wasmJsBrowserDevelopmentRun") {
    val list = mutableListOf<Proxy>(
        Proxy(mutableListOf("/api"), "https://api-bingewise.com", mutableMapOf<String, String>(), true, true),
        Proxy(mutableListOf("/lemmy"), "https://lemmy.world", mutableMapOf("^/lemmy" to ""), true, true),
        Proxy(mutableListOf("/bluesky"), "https://bsky.social", mutableMapOf("^/bluesky" to ""), true, true),
        Proxy(mutableListOf("/tmdb"), "https://api.themoviedb.org/3", mutableMapOf("^/tmdb" to ""), true, true),
        Proxy(mutableListOf("/tastedive"), "https://tastedive.com", mutableMapOf("^/tastedive" to ""), true, true),
        // Buffer GraphQL has no CORS headers for browsers — route through the dev proxy.
        Proxy(mutableListOf("/buffer"), "https://api.buffer.com", mutableMapOf("^/buffer" to ""), true, true)
    )
    devServerProperty = devServerProperty.get().copy(port = 8080, proxy = list)
}