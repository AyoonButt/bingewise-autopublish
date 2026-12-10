package com.bingewise.mkt.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.toComposeImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.jetbrains.skia.Image

private object ImageBitmapCache {
    private const val MAX_SIZE = 20
    private val cache = LinkedHashMap<Int, ImageBitmap>()

    private fun keyFor(bytes: ByteArray): Int {
        var h = bytes.size
        val step = (bytes.size / 8).coerceAtLeast(1)
        var i = 0
        while (i < bytes.size) {
            h = h * 31 + bytes[i].toInt()
            i += step
        }
        return h
    }

    operator fun get(bytes: ByteArray): ImageBitmap? = cache[keyFor(bytes)]

    operator fun set(bytes: ByteArray, bitmap: ImageBitmap) {
        val key = keyFor(bytes)
        if (cache.containsKey(key)) return
        if (cache.size >= MAX_SIZE) {
            val evict = cache.keys.first()
            cache.remove(evict)
        }
        cache[key] = bitmap
    }
}

actual fun cacheCapturedPreview(bytes: ByteArray, bitmap: ImageBitmap) {
    ImageBitmapCache[bytes] = bitmap
}

@Composable
private fun ShimmerPlaceholder(modifier: Modifier) {
    val transition = rememberInfiniteTransition(label = "shimmer")
    val offset by transition.animateFloat(
        initialValue = -1f,
        targetValue = 2f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 1200, easing = LinearEasing),
            repeatMode = RepeatMode.Restart
        ),
        label = "shimmerOffset"
    )
    val brush = Brush.linearGradient(
        colors = listOf(
            Color(0xFF2A2A2A),
            Color(0xFF3A3A3A),
            Color(0xFF2A2A2A),
        ),
        start = Offset(offset * 300f, 0f),
        end = Offset(offset * 300f + 200f, 200f)
    )
    Box(modifier.background(brush, RoundedCornerShape(12.dp)))
}

@Composable
actual fun WatchlistImagePreview(bytes: ByteArray, modifier: Modifier) {
    var bitmap: ImageBitmap? by remember(bytes) { mutableStateOf(ImageBitmapCache[bytes]) }

    LaunchedEffect(bytes) {
        if (bitmap != null) return@LaunchedEffect
        val decoded = withContext(Dispatchers.Default) {
            runCatching {
                Image.makeFromEncoded(bytes).toComposeImageBitmap()
            }.getOrNull()
        }
        if (decoded != null) {
            ImageBitmapCache[bytes] = decoded
            bitmap = decoded
        }
    }

    val b = bitmap
    val aspect = if (b != null) b.width.toFloat() / b.height.toFloat() else 1080f / 1920f
    val shape = RoundedCornerShape(12.dp)

    Box(
        modifier
            .aspectRatio(aspect)
            .clip(shape)
    ) {
        if (b == null) {
            ShimmerPlaceholder(Modifier.fillMaxSize())
        }
        AnimatedVisibility(
            visible = b != null,
            enter = fadeIn(animationSpec = tween(300, easing = LinearEasing)),
            modifier = Modifier.fillMaxSize()
        ) {
            if (b != null) {
                Image(
                    bitmap = b,
                    contentDescription = "Generated card",
                    modifier = Modifier.fillMaxSize().clip(shape),
                    contentScale = ContentScale.Fit
                )
            }
        }
    }
}
