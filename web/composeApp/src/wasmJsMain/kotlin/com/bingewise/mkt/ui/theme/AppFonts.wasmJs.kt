package com.bingewise.mkt.ui.theme

import androidx.compose.ui.text.font.FontFamily

actual object AppFonts {
    // For Wasm, we use standard family aliases and rely on the index.html CSS 
    // to map them to the premium Google Fonts (Inter, Bebas, Lora).
    actual val Title: FontFamily = FontFamily.SansSerif
    actual val Heading: FontFamily = FontFamily.SansSerif
    actual val Editorial: FontFamily = FontFamily.Serif
    actual val Mono: FontFamily = FontFamily.Monospace
}
