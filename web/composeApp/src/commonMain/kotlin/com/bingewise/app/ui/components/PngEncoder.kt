package com.bingewise.app.ui.components

import androidx.compose.ui.graphics.ImageBitmap

/**
 * Encode an [ImageBitmap] into PNG bytes (platform-specific).
 * Returns null if encoding fails.
 */
internal expect fun encodePng(image: ImageBitmap): ByteArray?