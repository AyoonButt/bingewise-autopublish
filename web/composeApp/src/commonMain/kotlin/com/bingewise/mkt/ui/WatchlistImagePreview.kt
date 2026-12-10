package com.bingewise.mkt.ui

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap

/** Renders a generated PNG card at the given size. */
@Composable
expect fun WatchlistImagePreview(bytes: ByteArray, modifier: Modifier)

/**
 * Registers an already-decoded [bitmap] for [bytes] so the next
 * [WatchlistImagePreview] paints the frame immediately instead of decoding the
 * freshly captured PNG again (a full 1080x1920 decode per preview).
 */
expect fun cacheCapturedPreview(bytes: ByteArray, bitmap: ImageBitmap)