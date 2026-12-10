package com.bingewise.mkt

import androidx.compose.ui.ExperimentalComposeUiApi
import androidx.compose.ui.window.ComposeViewport
import coil3.ImageLoader
import coil3.SingletonImageLoader
import coil3.annotation.ExperimentalCoilApi
import coil3.network.ktor3.KtorNetworkFetcherFactory
import com.bingewise.mkt.data.installTauriBridge

@OptIn(ExperimentalComposeUiApi::class, ExperimentalCoilApi::class)
fun main() {
    // Routes the dev-server proxy paths through Rust when running in the Tauri
    // desktop shell (no CORS, no webpack proxy). No-op in a plain browser.
    installTauriBridge()
    SingletonImageLoader.setSafe { context ->
        ImageLoader.Builder(context)
            .components { add(KtorNetworkFetcherFactory()) }
            .build()
    }
    ComposeViewport(viewportContainerId = "webApp") {
        MarketingStudioApp()
    }
}