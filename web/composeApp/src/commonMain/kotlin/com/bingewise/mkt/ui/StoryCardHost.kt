package com.bingewise.mkt.ui

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import com.bingewise.app.ui.components.WatchlistStoryCard
import com.bingewise.app.ui.components.rememberStoryCardRenderer
import com.bingewise.shared.domain.model.WatchlistDto
import com.bingewise.shared.domain.model.WatchlistMediaItemDto
import com.bingewise.mkt.graphics.RenderStoryCardInput
import com.bingewise.mkt.graphics.loadCtaAssets
import com.bingewise.mkt.graphics.loadCtaAssetsAsync
import com.bingewise.mkt.graphics.parseCoverColor
import com.bingewise.mkt.graphics.renderStoryCard
import com.bingewise.mkt.model.StoryCardVariant
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay

private val CardSizeDp = 1080.dp to 1920.dp

/** Copy edits land one keystroke at a time; coalesce bursts into one capture. */
private const val CaptureDebounceMillis = 220L

/**
 * Identifies the artwork a render depends on. Deliberately excludes the
 * headline and accent colour: a copy/colour tweak must re-capture the card, not
 * throw away images that are already decoded.
 */
private data class CardArtKey(
    val variant: StoryCardVariant,
    val width: Int,
    val height: Int,
    val paths: List<String>
)

/**
 * Everything a capture depends on. A host whose content is unchanged is never
 * re-encoded, so a late poster load or any unrelated recomposition of the host
 * cannot trigger a second full-size PNG render.
 */
private data class CaptureKey(
    val art: CardArtKey,
    val revision: Int,
    val watchlist: WatchlistDto,
    val items: List<WatchlistMediaItemDto>
)

/**
 * Number of poster loads a variant needs to finish before its capture is
 * meaningful. Mirrors the original app's per-variant gate exactly.
 */
private fun requiredLoads(items: List<WatchlistMediaItemDto>, variant: StoryCardVariant): Int = when (variant) {
    StoryCardVariant.MARQUEE_LIGHTBOX -> items.size.coerceAtMost(3)
    StoryCardVariant.RED_CARPET_GALLERY -> items.size.coerceAtMost(3)
    StoryCardVariant.EDITORIAL_SPREAD -> items.size.coerceAtMost(3)
    StoryCardVariant.POLAROID_SCATTER -> items.size
    StoryCardVariant.PODIUM_3D -> items.size.coerceAtMost(3)
    StoryCardVariant.COLLAGE -> items.size.coerceAtMost(12)
    StoryCardVariant.FAN -> items.size.coerceAtMost(4)
    StoryCardVariant.VHS_RETRO -> items.size.coerceAtMost(4)
    StoryCardVariant.FILM_STRIP -> items.size.coerceAtMost(12)
    StoryCardVariant.STREAMING_UI -> items.size.coerceAtMost(5)
    StoryCardVariant.HERO -> items.size.coerceAtMost(1)
    StoryCardVariant.CTA -> 0 // CTA frame has no poster loads
}

internal fun composeCardVariant(variant: StoryCardVariant): com.bingewise.app.ui.components.StoryCardVariant? =
    when (variant) {
        StoryCardVariant.COLLAGE -> com.bingewise.app.ui.components.StoryCardVariant.COLLAGE
        StoryCardVariant.HERO -> com.bingewise.app.ui.components.StoryCardVariant.HERO
        StoryCardVariant.FAN -> com.bingewise.app.ui.components.StoryCardVariant.FAN
        StoryCardVariant.MARQUEE_LIGHTBOX -> com.bingewise.app.ui.components.StoryCardVariant.MARQUEE_LIGHTBOX
        StoryCardVariant.RED_CARPET_GALLERY -> com.bingewise.app.ui.components.StoryCardVariant.RED_CARPET_GALLERY
        StoryCardVariant.EDITORIAL_SPREAD -> com.bingewise.app.ui.components.StoryCardVariant.EDITORIAL_SPREAD
        StoryCardVariant.POLAROID_SCATTER -> com.bingewise.app.ui.components.StoryCardVariant.POLAROID_SCATTER
        StoryCardVariant.PODIUM_3D -> com.bingewise.app.ui.components.StoryCardVariant.PODIUM_3D
        StoryCardVariant.VHS_RETRO -> com.bingewise.app.ui.components.StoryCardVariant.VHS_RETRO
        StoryCardVariant.FILM_STRIP -> com.bingewise.app.ui.components.StoryCardVariant.FILM_STRIP
        StoryCardVariant.STREAMING_UI -> com.bingewise.app.ui.components.StoryCardVariant.STREAMING_UI
        StoryCardVariant.CTA -> null
    }

private fun requirePngDimensions(bytes: ByteArray, width: Int, height: Int) {
    val signature = byteArrayOf(0x89.toByte(), 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A)
    if (bytes.size < 24 || !bytes.copyOfRange(0, 8).contentEquals(signature)) {
        error("Renderer returned invalid PNG data")
    }

    fun readInt(offset: Int): Int =
        ((bytes[offset].toInt() and 0xFF) shl 24) or
            ((bytes[offset + 1].toInt() and 0xFF) shl 16) or
            ((bytes[offset + 2].toInt() and 0xFF) shl 8) or
            (bytes[offset + 3].toInt() and 0xFF)

    val actualWidth = readInt(16)
    val actualHeight = readInt(20)
    if (actualWidth != width || actualHeight != height) {
        error("Renderer returned ${actualWidth}x${actualHeight}; expected ${width}x$height")
    }
}

/**
 * Renders the *original* WatchlistStoryCard composable (vendored verbatim) at
 * its exact target platform preset dimensions under Density(1f). This allows Compose's
 * layout system (weights, flexboxes, flows) to automatically condense and bring content
 * closer together naturally without any squishing or cropping.
 */
@Composable
fun StoryCardComposeHost(
    watchlist: WatchlistDto,
    items: List<WatchlistMediaItemDto>,
    variant: StoryCardVariant,
    revision: Int,
    targetWidth: Int = 1080,
    targetHeight: Int = 1920,
    modifier: Modifier = Modifier,
    onCaptureStarted: () -> Unit = {},
    onCaptureError: (String) -> Unit = {},
    onCaptured: (ByteArray) -> Unit
) {
    val renderer = rememberStoryCardRenderer()
    val artKey = remember(items, variant, targetWidth, targetHeight) {
        CardArtKey(
            variant = variant,
            width = targetWidth,
            height = targetHeight,
            paths = items.map { it.posterPath ?: it.backdropPath ?: "" }
        )
    }
    val captureKey = remember(artKey, revision, watchlist, items) {
        CaptureKey(artKey, revision, watchlist, items)
    }
    var resolvedPosters by remember(artKey) { mutableStateOf(emptySet<Int>()) }
    var captureError by remember(artKey) { mutableStateOf<String?>(null) }
    var capturedKey by remember(artKey) { mutableStateOf<CaptureKey?>(null) }
    val currentOnCaptureStarted by rememberUpdatedState(onCaptureStarted)
    val currentOnCaptureError by rememberUpdatedState(onCaptureError)
    val currentOnCaptured by rememberUpdatedState(onCaptured)
    val required = requiredLoads(items, variant)
    val ready = (0 until required).all { it in resolvedPosters }

    if (variant == StoryCardVariant.CTA) {
        Box(
            modifier = modifier
                .aspectRatio(targetWidth.toFloat() / targetHeight.toFloat())
                .clipToBounds(),
            contentAlignment = Alignment.Center
        ) {
            if (!ready) CircularProgressIndicator() else Text("Rendering CTA preview…")
        }
    } else {
        BoxWithConstraints(
            modifier = modifier
                .aspectRatio(targetWidth.toFloat() / targetHeight.toFloat())
                .clipToBounds()
        ) {
            val scale = maxWidth.value / targetWidth.toFloat()
            CompositionLocalProvider(LocalDensity provides Density(1f)) {
                Box(
                    modifier = Modifier
                        .graphicsLayer {
                            scaleX = scale
                            scaleY = scale
                            transformOrigin = TransformOrigin(0f, 0f)
                        }
                        .requiredSize(targetWidth.dp, targetHeight.dp)
                        .then(renderer.graphicsLayerModifier)
                ) {
                    // Rebuilt whenever the artwork changes so every image
                    // reports its load state again (Coil keeps a painter in
                    // Success, so a re-armed gate would otherwise wait forever).
                    key(artKey) {
                        WatchlistStoryCard(
                            watchlist = watchlist,
                            items = items,
                            variant = requireNotNull(composeCardVariant(variant)),
                            onPosterResolved = { i -> resolvedPosters = resolvedPosters + i },
                            modifier = Modifier.matchParentSize()
                        )
                    }
                }
            }
            if (!ready) {
                Box(Modifier.matchParentSize(), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator()
                }
            }
        }
    }

    captureError?.let {
        Text("Preview capture failed: $it", color = androidx.compose.material3.MaterialTheme.colorScheme.error)
    } ?: Text(
        when {
            variant == StoryCardVariant.CTA -> "Rendering CTA preview…"
            ready -> "Poster loads complete — capturing PNG at ${targetWidth}x${targetHeight}"
            else -> "Loading posters… (${resolvedPosters.size}/$required)"
        },
        style = androidx.compose.material3.MaterialTheme.typography.bodySmall
    )

    LaunchedEffect(captureKey, ready, resolvedPosters) {
        if (!ready) return@LaunchedEffect
        // The previous PNG still describes this card exactly, so skip the render
        // and the encode rather than rebuilding byte-identical output.
        if (capturedKey == captureKey) return@LaunchedEffect
        currentOnCaptureStarted()
        captureError = null
        try {
            delay(CaptureDebounceMillis)
            withFrameNanos { }
            val png = if (variant == StoryCardVariant.CTA) {
                val assets = loadCtaAssetsAsync() ?: loadCtaAssets()
                renderStoryCard(
                    RenderStoryCardInput(
                        width = targetWidth,
                        height = targetHeight,
                        accent = parseCoverColor(watchlist.coverColor),
                        watchlistName = watchlist.name,
                        itemCount = watchlist.itemCount,
                        seed = watchlist.id.toInt(),
                        variant = StoryCardVariant.CTA,
                        logoBytes = assets.logoBytes,
                        appStoreBadgeBytes = assets.appStoreBadgeBytes,
                        googlePlayBadgeBytes = assets.googlePlayBadgeBytes
                    )
                )
            } else {
                val captured = renderer.captureToPng()
                // Hand the preview the freshly rendered bitmap so it does not
                // decode the PNG it was just encoded from.
                cacheCapturedPreview(captured.png, captured.bitmap)
                captured.png
            }
            requirePngDimensions(png, targetWidth, targetHeight)
            capturedKey = captureKey
            currentOnCaptured(png)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            val message = e.message ?: e::class.simpleName ?: "Unknown capture error"
            captureError = message
            currentOnCaptureError(message)
        }
    }
}
