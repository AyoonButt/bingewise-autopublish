package com.bingewise.app.ui.components

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.GenericShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.draw.blur
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.layer.drawLayer
import androidx.compose.ui.graphics.rememberGraphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import com.bingewise.mkt.ui.StoryFonts
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.unit.toIntSize
import coil3.compose.AsyncImage
import coil3.compose.AsyncImagePainter
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.graphics.Outline
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.LayoutDirection
import kotlin.math.floor

import com.bingewise.mkt.ui.theme.AppFonts




import com.bingewise.shared.domain.model.WatchlistDto
import com.bingewise.shared.domain.model.WatchlistMediaItemDto
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/**
 * Story-card dimensions (9:16). The card is rendered at exactly this pixel
 * size (under Density(1f)) and encoded to a PNG shareable image.
 */
val StoryCardSize = IntSize(width = 1080, height = 1920)

/**
 * Available story card designs. "Regenerate" cycles through these while
 * reshuffling the poster order.
 */
enum class StoryCardVariant {
    COLLAGE,
    HERO,
    FAN,
    MARQUEE_LIGHTBOX,
    RED_CARPET_GALLERY,
    EDITORIAL_SPREAD,
    POLAROID_SCATTER,
    PODIUM_3D,
    VHS_RETRO,
    FILM_STRIP,
    STREAMING_UI
}

/**
 * A shareable "story" card for a watchlist, similar to Spotify playlist stories.
 * Rendered at [StoryCardSize] pixels and captured via [StoryCardRenderer].
 *
 * Note: text/padding values are effectively pixels because the card is always
 * composed under Density(1f) - they are tuned for the 1080x1920 canvas.
 *
 * @param onPosterResolved Called with the poster index once its image has
 * finished loading (success or error), so callers can gate capture until the
 * card is fully rendered.
 */
@Composable
fun WatchlistStoryCard(
    watchlist: WatchlistDto,
    items: List<WatchlistMediaItemDto>,
    variant: StoryCardVariant = StoryCardVariant.COLLAGE,
    onPosterResolved: ((Int) -> Unit)? = null,
    modifier: Modifier = Modifier,
    scatterSeed: Long = 0L
) {
    val accent = com.bingewise.app.ui.sheets.parseCoverColor(watchlist.coverColor)
    // Layouts cap their own counts below this; 12 lets the bumpable layouts
    // (Collage grid, Neon grid, Film strip) show more without crowding others.
    // Polaroid always receives the unfiltered list so it can scale freely.
    val posters = items.take(12)

    Box(
        modifier = modifier
            .fillMaxSize()
            // Background fills full bounds first, then clip constrains child
            // content so nothing renders outside the 1080×1920 canvas.
            .background(
                Brush.verticalGradient(
                    colors = listOf(
                        accent.copy(alpha = 0.35f),
                        Color(0xFF0E0E13),
                        Color(0xFF0E0E13),
                        accent.copy(alpha = 0.45f)
                    )
                )
            )
            .clip(RoundedCornerShape(0.dp))
    ) {
        when (variant) {
            StoryCardVariant.HERO -> HeroLayout(watchlist, posters, accent, onPosterResolved)

            StoryCardVariant.MARQUEE_LIGHTBOX -> MarqueeLightboxLayout(watchlist, posters, accent, onPosterResolved)
            StoryCardVariant.RED_CARPET_GALLERY -> RedCarpetGalleryLayout(watchlist, posters, accent, onPosterResolved)
            StoryCardVariant.EDITORIAL_SPREAD -> EditorialSpreadLayout(watchlist, posters, accent, onPosterResolved)
            StoryCardVariant.POLAROID_SCATTER -> PolaroidScatterLayout(watchlist, items, accent, onPosterResolved, scatterSeed)
            StoryCardVariant.PODIUM_3D -> Podium3DLayout(watchlist, posters, accent, onPosterResolved)
            StoryCardVariant.VHS_RETRO -> VHSRetroLayout(watchlist, posters, accent, onPosterResolved)
            StoryCardVariant.FILM_STRIP -> FilmStripLayout(watchlist, posters, accent, onPosterResolved)
            StoryCardVariant.STREAMING_UI -> StreamingUiLayout(watchlist, items, accent, onPosterResolved)
            StoryCardVariant.COLLAGE -> FramedLayout(watchlist, posters, accent, onPosterResolved) {
                CollagePosters(posters, onPosterResolved)
            }
            StoryCardVariant.FAN -> FramedLayout(watchlist, posters, accent, onPosterResolved) {
                FanPosters(posters, onPosterResolved)
            }
        }
    }
}

@Composable
private fun MarqueeLightboxLayout(
    watchlist: WatchlistDto,
    posters: List<WatchlistMediaItemDto>,
    accent: Color,
    onPosterResolved: ((Int) -> Unit)?
) {
    val shown = posters.take(3)

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color(0xFF070A12))
    ) {
        // Deep ambient pulse glow
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(
                    Brush.radialGradient(
                        colors = listOf(
                            Color(0xFFFFC107).copy(alpha = 0.22f),
                            Color.Transparent
                        )
                    )
                )
        )

        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(48.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Spacer(modifier = Modifier.height(16.dp))

            // Smooth Lightbulb Marquee Signboard with Multi-Stage Blur Bloom
            Box(contentAlignment = Alignment.Center) {
                // 1. Marquee Outer Bloom Glow
                Box(
                    modifier = Modifier
                        .matchParentSize()
                        .blur(20.dp)
                        .background(Color(0xFFFFC107).copy(alpha = 0.5f), RoundedCornerShape(32.dp))
                )

                // 2. Marquee Signboard Body
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(32.dp))
                        .background(Color(0xFF141422))
                        .border(4.dp, Color(0xFFFFC107), RoundedCornerShape(32.dp))
                        .drawBehind {
                            val bulbRadius = 6f
                            val spacing = 24f
                            val bulbColor = Color(0xFFFFE082)
                            var x = 20f
                            while (x < size.width - 20f) {
                                drawCircle(bulbColor, bulbRadius, Offset(x, 12f))
                                drawCircle(bulbColor, bulbRadius, Offset(x, size.height - 12f))
                                x += spacing
                            }
                            var y = 20f
                            while (y < size.height - 20f) {
                                drawCircle(bulbColor, bulbRadius, Offset(12f, y))
                                drawCircle(bulbColor, bulbRadius, Offset(size.width - 12f, y))
                                y += spacing
                            }
                        }
                        .padding(horizontal = 32.dp, vertical = 28.dp),
                    contentAlignment = Alignment.Center
                ) {
                    Text(
                        text = "NOW SHOWING: ${watchlist.name.uppercase()}",
                        fontFamily = StoryFonts.monoBold(),
                        fontWeight = FontWeight.Black,
                        fontSize = 28.sp,
                        letterSpacing = 4.sp,
                        color = Color(0xFFFFC107),
                        textAlign = TextAlign.Center,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis
                    )
                }
            }

            Spacer(modifier = Modifier.height(44.dp))

            // Lightbox Poster Display with Outer Blur Bloom
            Box(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
                contentAlignment = Alignment.Center
            ) {
                Row(
                    horizontalArrangement = Arrangement.spacedBy(20.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    shown.forEachIndexed { globalIdx, p ->
                        val neonColor = when (globalIdx % 3) {
                            0 -> Color(0xFFFFD54F)
                            1 -> Color(0xFF00E5FF)
                            else -> Color(0xFFFF4081)
                        }
                        Column(
                            modifier = Modifier.weight(1f),
                            horizontalAlignment = Alignment.CenterHorizontally
                        ) {
                            Box(contentAlignment = Alignment.Center) {
                                // Lightbox Outer Bloom Glow (strong halo behind the whole panel)
                                Box(
                                    modifier = Modifier
                                        .matchParentSize()
                                        .blur(24.dp)
                                        .background(neonColor.copy(alpha = 0.5f), RoundedCornerShape(30.dp))
                                )

                                // Outer beveled matte bezel removed to eliminate outer rectangle
                                // Neon lightbox tube (soft glow + bright core) over an internal
                                // backlit wash so the panel looks internally illuminated.
                                Box(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .clip(RoundedCornerShape(24.dp))
                                        .background(
                                            Brush.verticalGradient(
                                                listOf(
                                                    neonColor.copy(alpha = 0.30f),
                                                    Color(0xFF0B0B14),
                                                    Color(0xFF0B0B14),
                                                    neonColor.copy(alpha = 0.18f)
                                                )
                                            )
                                        )
                                        .drawBehind {
                                            val r = CornerRadius(24f, 24f)
                                            // soft outer neon glow
                                            drawRoundRect(color = neonColor.copy(alpha = 0.55f), topLeft = Offset(0f, 0f), size = size, cornerRadius = r, style = Stroke(width = 12f))
                                            // bright neon core
                                            drawRoundRect(color = neonColor, topLeft = Offset(0f, 0f), size = size, cornerRadius = r, style = Stroke(width = 4f))
                                        }
                                        .padding(4.dp)
                                ) {
                                    Box(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .clip(RoundedCornerShape(20.dp))
                                            .background(Color(0xFF000000))
                                            .padding(8.dp)
                                    ) {
                                        // Clip the whole glass (poster + glare + gloss) to rounded
                                        // corners so every edge of the glass is rounded.
                                        Box(
                                            modifier = Modifier
                                                .fillMaxWidth()
                                                .clip(RoundedCornerShape(14.dp))
                                        ) {
                                            StoryPoster(
                                                url = p.posterPath,
                                                onResolved = { onPosterResolved?.invoke(globalIdx) },
                                                modifier = Modifier.fillMaxWidth()
                                            )

                                            // Backlit glow bleeding inward from the frame (lightbox feel)
                                            Box(
                                                modifier = Modifier
                                                    .matchParentSize()
                                                    .drawBehind {
                                                        drawRect(
                                                            Brush.radialGradient(
                                                                colors = listOf(
                                                                    neonColor.copy(alpha = 0.28f),
                                                                    Color.Transparent
                                                                ),
                                                                center = Offset(size.width / 2f, size.height / 2f),
                                                                radius = size.width * 0.85f
                                                            )
                                                        )
                                                    }
                                            )

                                            // Diagonal glass glare overlay
                                            Canvas(modifier = Modifier.matchParentSize()) {
                                                drawRect(
                                                    brush = Brush.linearGradient(
                                                        colors = listOf(
                                                            Color.White.copy(alpha = 0.28f),
                                                            Color.White.copy(alpha = 0.06f),
                                                            Color.Transparent
                                                        ),
                                                        start = Offset(size.width * 0.08f, 0f),
                                                        end = Offset(size.width * 0.9f, size.height)
                                                    )
                                                )
                                            }

                                            // Glossy reflection streak across the glass top
                                            Box(
                                                modifier = Modifier
                                                    .fillMaxWidth()
                                                    .height(40.dp)
                                                    .background(
                                                        Brush.verticalGradient(
                                                            listOf(
                                                                Color.White.copy(alpha = 0.30f),
                                                                Color.Transparent
                                                            )
                                                        )
                                                    )
                                            )
                                        }
                                    }
                                }
                            }

                            Spacer(modifier = Modifier.height(14.dp))

                            Text(
                                text = p.title.uppercase(),
                                fontFamily = StoryFonts.headline(),
                                fontWeight = FontWeight.Black,
                                fontSize = 18.sp,
                                color = Color.White,
                                textAlign = TextAlign.Center,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(36.dp))

            StoryFooter()
        }
    }
}

@Composable
private fun RedCarpetGalleryLayout(
    watchlist: WatchlistDto,
    posters: List<WatchlistMediaItemDto>,
    accent: Color,
    onPosterResolved: ((Int) -> Unit)?
) {
    val shown = posters.take(3)

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(accent)
    ) {
        // Spotlight cone gradient shining from top center down
        Canvas(modifier = Modifier.fillMaxSize()) {
            drawRect(
                brush = Brush.verticalGradient(
                    colors = listOf(
                        Color(0xFFFFF4D6).copy(alpha = 0.32f),
                        Color.Transparent
                    ),
                    endY = size.height * 0.60f
                )
            )
        }

        Column(
            modifier = Modifier
                .fillMaxSize()
                // No horizontal padding: the perspective gallery (and its rope canvas)
                // must span the full image so off-screen rope ends clip at the true
                // image boundary instead of a padded inner edge. Header/title/footer
                // re-apply their own horizontal inset.
                .padding(top = 44.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Box(modifier = Modifier.fillMaxWidth().padding(horizontal = 40.dp)) {
                StoryHeader()
            }

            Spacer(modifier = Modifier.height(20.dp))

            Box(modifier = Modifier.fillMaxWidth().padding(horizontal = 40.dp)) {
                StoryTitleBlock(watchlist, accent)
            }

            Spacer(modifier = Modifier.height(24.dp))

            // Perspective Gallery (350px Inner Offset Lines Defining Trapezoid Poster Shape & Size)
            BoxWithConstraints(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
                contentAlignment = Alignment.TopStart
            ) {
                val density = LocalDensity.current
                val w = with(density) { constraints.maxWidth.toDp().toPx() }
                val h = with(density) { constraints.maxHeight.toDp().toPx() }

                val tan5 = 0.0875f // tan(5°)
                val deltaY = w * tan5 // Height offset for 5° angle across screen width
                val offsetInnerPx = minOf(350f, h * 0.22f) // 350px inner offset (capped at 22% height to prevent inversion)

                // Outer Top Line: Starts 10 pixels below top-left corner, angled 5° downward
                val yTopOuterLeft = 10f
                val yTopOuterRight = yTopOuterLeft + deltaY

                // Inner Top Boundary Line: Offset 350px down from Outer Top Line
                val yTopInnerLeft = yTopOuterLeft + offsetInnerPx
                val yTopInnerRight = yTopOuterRight + offsetInnerPx

                // Outer Bottom Line: Lower carpet horizon seam (0.80 * h), angled 5° upward
                val yBottomOuterLeft = h * 0.80f
                val yBottomOuterRight = yBottomOuterLeft - deltaY
                val yBottomOuterMid = (yBottomOuterLeft + yBottomOuterRight) / 2f

                // Inner Bottom Boundary Line: Offset 350px up from Outer Bottom Line
                val yBottomInnerLeft = yBottomOuterLeft - offsetInnerPx
                val yBottomInnerRight = yBottomOuterRight - offsetInnerPx

                // 1. Canvas with 4 Parallel 5° Solid Lines (Top/Bottom 350dp Inner Offsets) and Red Carpet Below
                Canvas(modifier = Modifier.fillMaxSize()) {
                    // 1. Ceiling Region (Above Outer Top Line - Dark Gray)
                    val ceilingPath = Path().apply {
                        moveTo(0f, 0f)
                        lineTo(w, 0f)
                        lineTo(w, yTopOuterRight)
                        lineTo(0f, yTopOuterLeft)
                        close()
                    }
                    drawPath(path = ceilingPath, color = Color(0xFF181820))

                    // 2. Upper Picture Rail Trim (Between Outer Top Line and Inner Top Boundary Line)
                    val topTrimPath = Path().apply {
                        moveTo(0f, yTopOuterLeft)
                        lineTo(w, yTopOuterRight)
                        lineTo(w, yTopInnerRight)
                        lineTo(0f, yTopInnerLeft)
                        close()
                    }
                    drawPath(
                        path = topTrimPath,
                        brush = Brush.verticalGradient(
                            listOf(Color(0xFF22162B), Color(0xFF160E22))
                        )
                    )

                    // 3. Inner Gallery Wall Region (Between 350dp Inner Top Line and 350dp Inner Bottom Line)
                    val wallPath = Path().apply {
                        moveTo(0f, yTopInnerLeft)
                        lineTo(w, yTopInnerRight)
                        lineTo(w, yBottomInnerRight)
                        lineTo(0f, yBottomInnerLeft)
                        close()
                    }
                    drawPath(
                        path = wallPath,
                        brush = Brush.verticalGradient(
                            listOf(Color(0xFF281834), Color(0xFF100A18))
                        )
                    )

                    // 4. Lower Wainscoting Trim Band (Between Inner Bottom Line and Outer Bottom Line)
                    val bottomTrimPath = Path().apply {
                        moveTo(0f, yBottomInnerLeft)
                        lineTo(w, yBottomInnerRight)
                        lineTo(w, yBottomOuterRight)
                        lineTo(0f, yBottomOuterLeft)
                        close()
                    }
                    drawPath(
                        path = bottomTrimPath,
                        brush = Brush.verticalGradient(
                            listOf(Color(0xFF1A0E22), Color(0xFF2E1A3C))
                        )
                    )

                    val brassGold = Color(0xFFD4AF37)
                    val velvetRed = Color(0xFFB71C1C)

                    // Draw 2 Parallel 5° Solid Lines (inner boundary lines removed)
                    // 1. Outer Top Line - color matches the ceiling region above it
                    drawLine(Color(0xFF2A2A33), Offset(0f, yTopOuterLeft), Offset(w, yTopOuterRight), strokeWidth = 3.5f)
                    // 2. Outer Bottom Line - color matches the red carpet region below it
                    drawLine(Color(0xFF800000), Offset(0f, yBottomOuterLeft), Offset(w, yBottomOuterRight), strokeWidth = 3.5f)

                    // Red Carpet Floor Region (Everything BELOW the Outer Bottom Line)
                    val carpetPath = Path().apply {
                        moveTo(0f, yBottomOuterLeft)
                        lineTo(w, yBottomOuterRight)
                        lineTo(w, h)
                        lineTo(0f, h)
                        close()
                    }
                    drawPath(
                        path = carpetPath,
                        brush = Brush.verticalGradient(
                            colors = listOf(
                                Color(0xFF3A0000), // Dark distant shadow along horizon seam
                                Color(0xFF800000), // Mid-ground red carpet
                                Color(0xFFCC0000)  // Bright spotlight foreground
                            ),
                            startY = minOf(yBottomOuterLeft, yBottomOuterRight),
                            endY = h
                        )
                    )

                    // Improved Gold Stanchions: wide head, tall, round base & velvet ropes sagging off-screen
                    val postW = 17f
                    val postH = 256f
                    val headW = postW * 1.9f

                    val goldLight = Color(0xFFFFE37F)
                    val goldDark = Color(0xFF8C6D15)

                    fun drawStanchion(centerX: Float, topY: Float) {
                        val left = centerX - postW / 2f
                        val headLeft = centerX - headW / 2f
                        val ropePegY = topY + postH * 0.09f
                        val baseTop = topY + postH * 0.82f
                        val baseW = postW * 4.2f
                        val baseH = postH * 0.14f
                        // Dark shadow/backing disc under base for uniform color separation
                        drawOval(
                            color = Color(0xFF2A0000),
                            topLeft = Offset(centerX - baseW / 2f - 2f, baseTop + 1f),
                            size = Size(baseW + 4f, baseH + 2f)
                        )
                        // Round (elliptical) base disc with 3D metal gradient
                        drawOval(
                            brush = Brush.verticalGradient(listOf(goldLight, brassGold, goldDark)),
                            topLeft = Offset(centerX - baseW / 2f, baseTop),
                            size = Size(baseW, baseH)
                        )
                        // Base highlight arc (reflected sheen near the front lip)
                        drawOval(
                            color = Color.White.copy(alpha = 0.35f),
                            topLeft = Offset(centerX - baseW * 0.38f, baseTop + baseH * 0.18f),
                            size = Size(baseW * 0.76f, baseH * 0.22f)
                        )
                        // Stem (narrower than the head)
                        drawRoundRect(
                            brush = Brush.horizontalGradient(listOf(goldLight, brassGold, goldDark)),
                            topLeft = Offset(left, topY + postH * 0.16f),
                            size = Size(postW, baseTop - topY - postH * 0.16f),
                            cornerRadius = CornerRadius(3f, 3f)
                        )
                        // Wide head block (wider than the stem), chamfered top edges
                        val headTop = topY + postH * 0.05f
                        val headH = postH * 0.09f
                        drawRoundRect(
                            brush = Brush.horizontalGradient(listOf(goldLight, brassGold, goldDark)),
                            topLeft = Offset(headLeft, headTop),
                            size = Size(headW, headH),
                            cornerRadius = CornerRadius(3f, 3f)
                        )
                        // Finial ball capping the head
                        drawCircle(brassGold, radius = 8f, center = Offset(centerX, headTop - 3f))
                        drawCircle(goldLight, radius = 3f, center = Offset(centerX - 2.5f, headTop - 3f - 2.5f))
                        // Rope peg (on the head)
                        drawRect(
                            brush = Brush.horizontalGradient(listOf(goldLight, goldDark)),
                            topLeft = Offset(centerX - 2.5f, ropePegY - 3.5f),
                            size = Size(5f, 7f)
                        )
                    }

                    val ropeY = { y: Float -> y + postH * 0.09f }

                    // Three tall stanchions visible on the 5° angled horizon
                    val midCenterX = w * 0.5f
                    val midTopY = yBottomOuterMid - postH * 0.4f
                    drawStanchion(midCenterX, midTopY)
                    val midRopeEndY = ropeY(midTopY)

                    val leftCenterX = 56f
                    val leftTopY = yBottomOuterLeft - postH * 0.4f
                    drawStanchion(leftCenterX, leftTopY)
                    val leftRopeEndY = ropeY(leftTopY)

                    val rightCenterX = w - 56f
                    val rightTopY = yBottomOuterRight - postH * 0.4f
                    drawStanchion(rightCenterX, rightTopY)
                    val rightRopeEndY = ropeY(rightTopY)

                    fun drawRope(path: Path) {
                        drawPath(path, velvetRed, style = Stroke(width = 7f, cap = StrokeCap.Round))
                        drawPath(path, Color(0xFFE53935), style = Stroke(width = 2.2f, cap = StrokeCap.Round))
                    }

                    // Edge ropes reuse the exact same deep-sag geometry as the middle
                    // ropes (same span + postH * 0.7f droop). Their far ends run well
                    // past the image edges and are simply clipped by the canvas, so the
                    // visible portion keeps the full curve instead of being squashed to fit.
                    val ropeSpan = midCenterX - leftCenterX

                    clipRect(left = 0f, top = 0f, right = w, bottom = h) {
                        // Velvet Rope Left: full middle-ropes curve, clipped at the left image edge
                        val ropeLeftPath = Path().apply {
                            val startX = leftCenterX
                            val startY = leftRopeEndY
                            val endX = leftCenterX - ropeSpan
                            val endY = yBottomOuterLeft - postH * 0.4f + postH * 0.09f
                            moveTo(startX, startY)
                            val ctrlX = (startX + endX) / 2f
                            val ctrlY = (startY + endY) / 2f + postH * 0.7f
                            quadraticTo(ctrlX, ctrlY, endX, endY)
                        }
                        drawRope(ropeLeftPath)

                        // Velvet Rope Center: left stanchion -> middle stanchion (deep sag)
                        val ropeCenterLPath = Path().apply {
                            val startX = leftCenterX
                            val startY = leftRopeEndY
                            val endX = midCenterX
                            val endY = midRopeEndY
                            moveTo(startX, startY)
                            val ctrlX = (startX + endX) / 2f
                            val ctrlY = (startY + endY) / 2f + postH * 0.7f
                            quadraticTo(ctrlX, ctrlY, endX, endY)
                        }
                        drawRope(ropeCenterLPath)

                        // Velvet Rope Center: middle stanchion -> right stanchion (deep sag)
                        val ropeCenterRPath = Path().apply {
                            val startX = midCenterX
                            val startY = midRopeEndY
                            val endX = rightCenterX
                            val endY = rightRopeEndY
                            moveTo(startX, startY)
                            val ctrlX = (startX + endX) / 2f
                            val ctrlY = (startY + endY) / 2f + postH * 0.7f
                            quadraticTo(ctrlX, ctrlY, endX, endY)
                        }
                        drawRope(ropeCenterRPath)

                        // Velvet Rope Right: full middle-ropes curve, clipped at the right image edge
                        val ropeRightPath = Path().apply {
                            val startX = rightCenterX
                            val startY = rightRopeEndY
                            val endX = rightCenterX + ropeSpan
                            val endY = yBottomOuterRight - postH * 0.4f + postH * 0.09f
                            moveTo(startX, startY)
                            val ctrlX = (startX + endX) / 2f
                            val ctrlY = (startY + endY) / 2f + postH * 0.7f
                            quadraticTo(ctrlX, ctrlY, endX, endY)
                        }
                        drawRope(ropeRightPath)
                    }
                }

                // 2. Non-Rectangular Trapezoid Framed Posters Touching the 350dp Inner Offset Lines Across Entire Edges
                val paddingPx = with(density) { 16.dp.toPx() }
                val gapPx = with(density) { 12.dp.toPx() }
                val posterCount = shown.size
                val totalGaps = gapPx * (posterCount - 1)

                // Base poster width reference (as if all heights were equal).
                val basePosterW = (w - (paddingPx * 2) - totalGaps) / posterCount

                // Precompute each poster's height at its nominal position so width can
                // scale with height (preserving aspect ratio) instead of staying constant.
                val pitch = basePosterW + gapPx
                val heights = List(posterCount) { idx ->
                    val x = paddingPx + idx * pitch
                    val yTop = yTopInnerLeft + x * tan5
                    val yBottom = yBottomInnerLeft - x * tan5
                    (yBottom - yTop).coerceAtLeast(10f)
                }
                // Reference height (the middle/largest poster) keeps the base width.
                val refH = heights[posterCount / 2]
                val widths = List(posterCount) { idx ->
                    (basePosterW * (heights[idx] / refH)).coerceAtLeast(20f)
                }

                // Centered, evenly spaced row using the per-poster scaled widths.
                val totalW = widths.sum() + totalGaps
                var cursorX = (w - totalW) / 2f

                shown.forEachIndexed { globalIdx, p ->
                    val xLeft = cursorX
                    cursorX += widths[globalIdx] + gapPx

                    val yTopL = yTopInnerLeft + xLeft * tan5
                    val yBottomL = yBottomInnerLeft - xLeft * tan5

                    val boxH = (yBottomL - yTopL).coerceAtLeast(10f)
                    val boxW = widths[globalIdx]
                    val boxX = xLeft
                    val boxY = yTopL

                    // Non-rectangular trapezoid shape where top & bottom edges touch the 350dp 5° inner offset lines
                    val trapezoidShape = GenericShape { size, _ ->
                        val slope = size.width * tan5
                        moveTo(0f, 0f)
                        lineTo(size.width, slope)
                        lineTo(size.width, size.height - slope)
                        lineTo(0f, size.height)
                        close()
                    }

                    Box(
                        modifier = Modifier
                            .offset(
                                x = with(density) { boxX.toDp() },
                                y = with(density) { boxY.toDp() }
                            )
                            .width(with(density) { boxW.toDp() })
                            .height(with(density) { boxH.toDp() })
                            .shadow(elevation = 14.dp, shape = trapezoidShape, clip = false)
                            .clip(trapezoidShape)
                            .background(Color(0xFF1A1424))
                    ) {
                        // Poster Artwork fills the trapezoid edge-to-edge (no rotation,
                        // so the top corners are never clipped by the frame)
                        StoryPoster(
                            url = p.posterPath,
                            ratio = null,
                            contentScale = ContentScale.Crop,
                            onResolved = { onPosterResolved?.invoke(globalIdx) },
                            modifier = Modifier.fillMaxSize()
                        )

                        // 3D Ornate Gold Beveled Picture Frame drawn along the trapezoid perimeter
                        Canvas(modifier = Modifier.matchParentSize()) {
                            val slope = size.width * tan5
                            val framePath = Path().apply {
                                moveTo(0f, 0f)
                                lineTo(size.width, slope)
                                lineTo(size.width, size.height - slope)
                                lineTo(0f, size.height)
                                close()
                            }

                            val goldLight = Color(0xFFFFF8E1)
                            val goldBright = Color(0xFFFFD54F)
                            val goldCore = Color(0xFFD4AF37)
                            val goldShadow = Color(0xFF8C6D15)
                            val goldDeep = Color(0xFF5A4310)

                            // 1. Outer drop shadow (soft dark halo just outside the frame)
                            drawPath(framePath, Color.Black.copy(alpha = 0.5f), style = Stroke(width = 30f))
                            drawPath(framePath, Color.Black.copy(alpha = 0.28f), style = Stroke(width = 18f))

                            // 2. Outer bevel edge (dark, recessed outer rim)
                            drawPath(
                                path = framePath,
                                brush = Brush.linearGradient(
                                    listOf(goldDeep, goldShadow, goldDeep)
                                ),
                                style = Stroke(width = 26f)
                            )

                            // 3. Main thick gold bevel with diagonal metal sheen
                            drawPath(
                                path = framePath,
                                brush = Brush.linearGradient(
                                    listOf(
                                        goldLight,
                                        goldBright,
                                        goldCore,
                                        goldShadow,
                                        goldBright
                                    )
                                ),
                                style = Stroke(width = 18f)
                            )

                            // 4. Inner highlight lip (bright rim hugging the artwork)
                            drawPath(
                                path = framePath,
                                brush = Brush.linearGradient(
                                    listOf(Color.White, goldLight, goldLight, goldCore)
                                ),
                                style = Stroke(width = 6f)
                            )

                            // 5. Inner shadow cast by the frame onto the artwork (thin dark line inward)
                            drawPath(framePath, Color.Black.copy(alpha = 0.45f), style = Stroke(width = 3f))
                            drawPath(framePath, Color.Black.copy(alpha = 0.25f), style = Stroke(width = 8f))
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(16.dp))

            Text(
                text = "OFFICIAL PREMIERE SELECTION",
                fontFamily = StoryFonts.body(),
                fontWeight = FontWeight.Bold,
                fontSize = 18.sp,
                color = accent,
                letterSpacing = 3.sp
            )

            Spacer(modifier = Modifier.height(20.dp))

            Box(modifier = Modifier.fillMaxWidth().padding(horizontal = 40.dp)) {
                StoryFooter()
            }

            Spacer(modifier = Modifier.height(32.dp))
        }
    }
}

@Composable
private fun EditorialSpreadLayout(
    watchlist: WatchlistDto,
    posters: List<WatchlistMediaItemDto>,
    accent: Color,
    onPosterResolved: ((Int) -> Unit)?
) {
    val shown = posters.take(3)
    val n = shown.size

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color(0xFFF4F2ED))
            .padding(48.dp)
    ) {
        Column(
            modifier = Modifier.fillMaxSize(),
            verticalArrangement = Arrangement.SpaceBetween
        ) {
            // Zine Masthead (matching reference 4)
            Column {
                Text(
                    text = "BingeWise Zine",
                    fontFamily = StoryFonts.body(),
                    fontWeight = FontWeight.Black,
                    fontSize = 64.sp,
                    color = Color(0xFF111111)
                )
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(3.dp)
                        .background(Color(0xFF111111))
                )
            }

            // Main Editorial Content
            Box(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .padding(vertical = 24.dp)
            ) {
                Column(
                    modifier = Modifier.fillMaxSize(),
                    verticalArrangement = Arrangement.SpaceBetween
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(24.dp),
                        verticalAlignment = Alignment.Top
                    ) {
                        shown.getOrNull(0)?.let { p ->
                            Column(modifier = Modifier.weight(1.1f)) {
                                Box(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .border(3.dp, Color(0xFF111111))
                                        .background(Color.White)
                                        .padding(4.dp)
                                ) {
                                    StoryPoster(
                                        url = p.posterPath,
                                        onResolved = { onPosterResolved?.invoke(0) },
                                        modifier = Modifier.fillMaxWidth()
                                    )
                                }
                                Spacer(modifier = Modifier.height(10.dp))
                                Text(
                                    text = p.title.uppercase(),
                                    fontFamily = StoryFonts.headline(),
                                    fontWeight = FontWeight.Black,
                                    fontSize = 24.sp,
                                    color = Color(0xFF111111),
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis
                                )
                                Text(
                                    text = "${p.releaseYear ?: "—"} • FEATURED PICK",
                                    fontFamily = StoryFonts.monoBold(),
                                    fontSize = 18.sp,
                                    color = Color(0xFF666666)
                                )
                            }
                        }

                        Column(
                            modifier = Modifier.weight(0.9f),
                            verticalArrangement = Arrangement.SpaceBetween
                        ) {
                            Text(
                                text = "THE CURATED WATCHLIST",
                                fontFamily = StoryFonts.headline(),
                                fontWeight = FontWeight.Black,
                                fontSize = 38.sp,
                                lineHeight = 44.sp,
                                color = Color(0xFF111111)
                            )
                            Spacer(modifier = Modifier.height(16.dp))
                            Text(
                                text = watchlist.name,
                                fontFamily = StoryFonts.body(),
                                fontSize = 32.sp,
                                color = Color(0xFF333333),
                                maxLines = 3,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                    }

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(24.dp)
                    ) {
                        shown.drop(1).take(2).forEachIndexed { idx, p ->
                            val globalIdx = idx + 1
                            Column(modifier = Modifier.weight(1f)) {
                                Box(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .border(2.dp, Color(0xFF111111))
                                        .background(Color.White)
                                        .padding(4.dp)
                                ) {
                                    StoryPoster(
                                        url = p.posterPath,
                                        onResolved = { onPosterResolved?.invoke(globalIdx) },
                                        modifier = Modifier.fillMaxWidth()
                                    )
                                }
                                Spacer(modifier = Modifier.height(8.dp))
                                Text(
                                    text = p.title.uppercase(),
                                    fontFamily = StoryFonts.headline(),
                                    fontWeight = FontWeight.Bold,
                                    fontSize = 20.sp,
                                    color = Color(0xFF111111),
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis
                                )
                                Text(
                                    text = "${p.releaseYear ?: "—"}",
                                    fontFamily = StoryFonts.monoBold(),
                                    fontSize = 16.sp,
                                    color = Color(0xFF666666)
                                )
                            }
                        }
                    }
                }
            }

            // Footer
            Column {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(3.dp)
                        .background(Color(0xFF111111))
                )
                Spacer(modifier = Modifier.height(12.dp))

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = watchlist.name.uppercase(),
                        fontFamily = StoryFonts.headline(),
                        fontWeight = FontWeight.Black,
                        fontSize = 28.sp,
                        color = Color(0xFF111111),
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f)
                    )
                    Text(
                        text = "VOL. 01 ISSUE 3 / EDITORIAL",
                        fontFamily = StoryFonts.monoBold(),
                        fontWeight = FontWeight.Bold,
                        fontSize = 18.sp,
                        color = Color(0xFF666666)
                    )
                }
            }
        }
    }
}

@Composable
private fun PolaroidScatterLayout(
    watchlist: com.bingewise.shared.domain.model.WatchlistDto,
    items: List<com.bingewise.shared.domain.model.WatchlistMediaItemDto>, // Unlimited list
    accent: Color,
    onPosterResolved: ((Int) -> Unit)?,
    scatterSeed: Long = 0L
) {
    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(
                Brush.verticalGradient(
                    listOf(
                        accent.copy(alpha = 0.35f),
                        Color(0xFF0E0E13),
                        Color(0xFF0E0E13),
                        accent.copy(alpha = 0.45f)
                    )
                )
            )
    ) {
        BoxWithConstraints(
            modifier = Modifier
                .fillMaxSize()
                .padding(top = 180.dp, bottom = 280.dp),
            contentAlignment = Alignment.Center
        ) {
            // Unlimited polaroids with per-regeneration pseudo-random offsets.
            // Fewer items -> bigger polaroids so the frame stays filled.
            val count = items.size
            val baseW = when {
                count <= 2 -> 430f
                count <= 4 -> 370f
                count <= 6 -> 320f
                count <= 9 -> 280f
                else -> 250f
            }
            val halfW = maxWidth.value / 2f
            val halfH = maxHeight.value / 2f

            items.forEachIndexed { index, p ->
                // Mix the per-regeneration seed with the index so a regenerate
                // shuffles positions even when the item list is the same.
                val mix = scatterSeed * 31L + index
                val seed1 = (mix * 37L + 11L).mod(100L).toInt()
                val seed2 = (mix * 13L + 29L).mod(100L).toInt()
                val seed3 = (mix * 23L + 47L).mod(100L).toInt()
                val seed4 = (mix * 31L + 7L).mod(100L).toInt()

                // Each polaroid varies in size (0.78x-1.27x) so they don't all match.
                val width = (baseW * (0.78f + seed1 * 0.005f)).dp
                val w = width.value
                val cardH = w / 0.66f + 24f // image + white frame + padding
                // Max offsets that keep the polaroid fully inside the scatter area.
                val dxMax = (halfW - (w / 2f + 24f)).coerceAtLeast(0f)
                val dyMax = (halfH - (cardH / 2f + 12f)).coerceAtLeast(0f)
                
                // Increased spread multipliers from 0.5f/0.8f to 1.2f/1.5f to spread
                // polaroids across the screen instead of clustering in the center.
                val dx = ((seed3 - 50) / 50f) * minOf(w * 1.2f, dxMax)
                val dy = ((seed4 - 50) / 50f) * minOf(w * 1.5f, dyMax)

                Polaroid(
                    poster = p,
                    width = width,
                    rotation = -25f + (seed2 * 0.5f), // Wider rotation range [-25, 25]
                    xOffset = dx.dp,
                    yOffset = dy.dp,
                    onResolved = { onPosterResolved?.invoke(index) }
                )
            }
        }

        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(72.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            StoryHeader()
            Spacer(modifier = Modifier.weight(1f))
            StoryTitleBlock(watchlist, accent)
            Spacer(modifier = Modifier.height(56.dp))
            StoryFooter()
        }
    }
}

@Composable
private fun Polaroid(
    poster: com.bingewise.shared.domain.model.WatchlistMediaItemDto,
    width: Dp,
    rotation: Float,
    xOffset: Dp,
    yOffset: Dp,
    onResolved: (() -> Unit)?
) {
    Box(
        modifier = Modifier
            .offset(x = xOffset, y = yOffset)
            .graphicsLayer {
                rotationZ = rotation
                shadowElevation = 18f
            }
            .background(Color.White, RoundedCornerShape(6.dp))
            .padding(10.dp)
    ) {
        AsyncImage(
            model = posterUrl(poster.posterPath ?: "", "w500"),
            contentDescription = null,
            contentScale = ContentScale.Crop,
            onState = { state ->
                if (state is AsyncImagePainter.State.Success || state is AsyncImagePainter.State.Error) {
                    onResolved?.invoke()
                }
            },
            modifier = Modifier
                .width(width)
                .aspectRatio(0.66f)
                .clip(RoundedCornerShape(4.dp))
        )
    }
}

@Composable
private fun Podium3DLayout(
    watchlist: com.bingewise.shared.domain.model.WatchlistDto,
    posters: List<com.bingewise.shared.domain.model.WatchlistMediaItemDto>,
    accent: Color,
    onPosterResolved: ((Int) -> Unit)?
) {
    Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        val first = posters.getOrNull(0)
        val firstBgPath = first?.backdropPath
        if (firstBgPath != null) {
            AsyncImage(
                model = fullBleedUrl(firstBgPath),
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize()
            )
            Box(modifier = Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.6f)))
        }

        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(72.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            StoryHeader()
            Spacer(modifier = Modifier.weight(1f))

            // Scaled widths and offsets to maximize use of space within bounds
            Box(modifier = Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                // Left (rank 2)
                posters.getOrNull(1)?.let { p ->
                    Box(modifier = Modifier.align(Alignment.CenterStart).offset(x = 16.dp).graphicsLayer { rotationY = 25f; scaleX = 0.85f; scaleY = 0.85f; alpha = 0.7f }) {
                        StoryPoster(url = p.posterPath, onResolved = { onPosterResolved?.invoke(1) }, modifier = Modifier.width(300.dp).clip(RoundedCornerShape(16.dp)))
                    }
                }

                // Center (rank1)
                posters.getOrNull(0)?.let { p ->
                    Box(modifier = Modifier.graphicsLayer { scaleX = 1.1f; scaleY = 1.1f; shadowElevation = 32f }) {
                        StoryPoster(url = p.posterPath, onResolved = { onPosterResolved?.invoke(0) }, modifier = Modifier.width(380.dp).clip(RoundedCornerShape(16.dp)))
                    }
                }

                // Right (rank3)
                posters.getOrNull(2)?.let { p ->
                    Box(modifier = Modifier.align(Alignment.CenterEnd).offset(x = (-16).dp).graphicsLayer { rotationY = -25f; scaleX = 0.85f; scaleY = 0.85f; alpha = 0.7f }) {
                        StoryPoster(url = p.posterPath, onResolved = { onPosterResolved?.invoke(2) }, modifier = Modifier.width(300.dp).clip(RoundedCornerShape(16.dp)))
                    }
                }

                // Outline numbers (behind)
                Text(text = "1", fontSize = 160.sp, color = Color.White.copy(alpha = 0.08f), fontWeight = FontWeight.Black, modifier = Modifier.align(Alignment.Center))
            }

            Spacer(modifier = Modifier.weight(1f))

            StoryTitleBlock(watchlist, accent)

            Spacer(modifier = Modifier.height(56.dp))

            StoryFooter()
        }
    }
}

/**
 * Shared "framed" layout: header, poster area (provided by [content]),
 * title block and footer. Used by the collage and fan variants.
 */
@Composable
private fun FramedLayout(
    watchlist: WatchlistDto,
    posters: List<WatchlistMediaItemDto>,
    accent: Color,
    onPosterResolved: ((Int) -> Unit)?,
    content: @Composable () -> Unit
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(72.dp),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        StoryHeader()

        Spacer(modifier = Modifier.height(56.dp))

        Box(modifier = Modifier.weight(1f), contentAlignment = Alignment.Center) {
            if (posters.isEmpty()) {
                EmptyPosterArea(watchlist, accent)
            } else {
                content()
            }
        }

        Spacer(modifier = Modifier.height(56.dp))

        StoryTitleBlock(watchlist, accent)

        Spacer(modifier = Modifier.height(56.dp))

        StoryFooter()
    }
}

@Composable
private fun StreamingUiLayout(
    watchlist: WatchlistDto,
    items: List<WatchlistMediaItemDto>,
    accent: Color,
    onPosterResolved: ((Int) -> Unit)?
) {
    val hero = items.firstOrNull()
    val rail = items.drop(1).take(4)

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color(0xFF0A0A0F))
    ) {
        // Hero background atmosphere
        if (hero != null) {
            val bg = hero.backdropPath ?: hero.posterPath
            if (bg != null) {
                AsyncImage(
                    model = fullBleedUrl(bg),
                    contentDescription = null,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier
                        .fillMaxSize()
                        .blur(32.dp)
                        .graphicsLayer { alpha = 0.25f }
                )
            }
        }

        // Subtle background glow
        Box(
            modifier = Modifier
                .fillMaxSize()
                .graphicsLayer { alpha = 0.2f }
                .background(Brush.radialGradient(listOf(accent, Color.Transparent)))
        )

        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(64.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            // Header
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Text(
                    text = "BINGEWISE",
                    style = MaterialTheme.typography.labelLarge,
                    color = accent,
                    fontWeight = FontWeight.Black,
                    letterSpacing = 2.sp
                )
                Text(
                    text = "MY LIST",
                    style = MaterialTheme.typography.labelLarge,
                    color = Color.White.copy(alpha = 0.6f),
                    fontWeight = FontWeight.Bold
                )
            }

            Spacer(modifier = Modifier.height(48.dp))

            // Featured Item
            Box(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
                contentAlignment = Alignment.Center
            ) {
                if (hero != null) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Box {
                            StoryPoster(
                                url = hero.posterPath,
                                onResolved = { onPosterResolved?.invoke(0) },
                                modifier = Modifier
                                    .width(520.dp)
                                    .clip(RoundedCornerShape(16.dp))
                                    .graphicsLayer { shadowElevation = 40f }
                            )

                            // Top 10 Badge (uses the actual list count if <= 10, otherwise falls back to 10 or hides)
                            val badgeCount = if (watchlist.itemCount in 1..10) watchlist.itemCount.toString() else "10"
                            Column(
                                modifier = Modifier
                                    .offset(x = (-8).dp, y = 20.dp)
                                    .background(accent, RoundedCornerShape(4.dp))
                                    .padding(horizontal = 12.dp, vertical = 6.dp),
                                horizontalAlignment = Alignment.CenterHorizontally
                            ) {
                                Text(
                                    text = "TOP",
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.Black,
                                    color = Color.White
                                )
                                Text(
                                    text = badgeCount,
                                    fontSize = 24.sp,
                                    fontWeight = FontWeight.Black,
                                    color = Color.White
                                )
                            }
                        }

                        Spacer(modifier = Modifier.height(32.dp))

                        // Controls
                        Row(
                            horizontalArrangement = Arrangement.spacedBy(16.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Box(
                                modifier = Modifier
                                    .clip(RoundedCornerShape(8.dp))
                                    .background(Color.White)
                                    .padding(horizontal = 48.dp, vertical = 16.dp)
                            ) {
                                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                    Canvas(modifier = Modifier.size(16.dp)) {
                                        val path = Path().apply {
                                            moveTo(0f, 0f)
                                            lineTo(size.width, size.height / 2f)
                                            lineTo(0f, size.height)
                                            close()
                                        }
                                        drawPath(path, Color.Black)
                                    }
                                    Text(
                                        text = "Play",
                                        fontWeight = FontWeight.Bold,
                                        color = Color.Black,
                                        fontSize = 24.sp
                                    )
                                }
                            }
                            Box(
                                modifier = Modifier
                                    .clip(RoundedCornerShape(8.dp))
                                    .background(Color.White.copy(alpha = 0.2f))
                                    .padding(horizontal = 48.dp, vertical = 16.dp)
                            ) {
                                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                    Text(
                                        text = "+",
                                        fontWeight = FontWeight.Bold,
                                        color = Color.White,
                                        fontSize = 24.sp
                                    )
                                    Text(
                                        text = "Save",
                                        fontWeight = FontWeight.Bold,
                                        color = Color.White,
                                        fontSize = 24.sp
                                    )
                                }
                            }
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(48.dp))

            // Rail Section
            Column(modifier = Modifier.fillMaxWidth()) {
                Text(
                    text = "Trending in ${watchlist.name}",
                    style = MaterialTheme.typography.titleLarge,
                    color = Color.White,
                    fontWeight = FontWeight.Bold,
                    fontSize = 32.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
                Spacer(modifier = Modifier.height(24.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(20.dp)) {
                    rail.forEachIndexed { i, p ->
                        StoryPoster(
                            url = p.posterPath,
                            onResolved = { onPosterResolved?.invoke(i + 1) },
                            modifier = Modifier
                                .weight(1f)
                                .clip(RoundedCornerShape(8.dp))
                        )
                    }
                    repeat(4 - rail.size) {
                        Spacer(modifier = Modifier.weight(1f))
                    }
                }
            }

            Spacer(modifier = Modifier.height(56.dp))

            StoryFooter()
        }
    }
}

/**
 * Film Strip Layout: rows of 35mm film strips framing landscape backdrop frames
 * (16:9). Adaptive — cells shrink so any count of items fits the available area.
 */
@Composable
private fun FilmStripLayout(
    watchlist: WatchlistDto,
    posters: List<WatchlistMediaItemDto>,
    accent: Color,
    onPosterResolved: ((Int) -> Unit)?
) {
    Box(
        modifier = Modifier.fillMaxSize().background(Color(0xFF0F0F0F))
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(72.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            StoryHeader()

            Spacer(modifier = Modifier.height(56.dp))

            Box(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
                contentAlignment = Alignment.Center
            ) {
                // Adaptive film strip: rows of 16:9 backdrop frames. Any count is
                // supported — cells auto-shrink so all rows fit the available height.
                BoxWithConstraints(
                    modifier = Modifier.fillMaxSize(),
                    contentAlignment = Alignment.Center
                ) {
                    val total = posters.size
                    if (total > 0) {
                        val cols = 3
                        val rows = (total + cols - 1) / cols
                        val rowMargin = 40.dp
                        val cellSpacing = 24.dp
                        val rowSpacing = 24.dp
                        // Vertical perforation band above/below each image so the frames
                        // sit BETWEEN the white sprocket-hole rows, not on top of them.
                        val holeBand = 36.dp

                        val availW = maxWidth - rowMargin * 2 - cellSpacing * (cols - 1)
                        val cellW = (availW / cols).coerceAtLeast(1.dp)
                        val cellH = cellW * (9f / 16f)
                        val stripH = cellH + holeBand * 2
                        val contentH = stripH * rows + rowSpacing * (rows - 1)
                        val scale = if (contentH > maxHeight) (maxHeight / contentH) else 1f
                        val finalCellW = cellW * scale
                        val finalCellH = cellH * scale
                        val finalStripH = stripH * scale

                        Column(verticalArrangement = Arrangement.spacedBy(rowSpacing)) {
                            posters.chunked(cols).forEachIndexed { rIndex, rowPosters ->
                                Box(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .height(finalStripH)
                                        .drawBehind {
                                            drawRect(Color.Black)
                                            val holeW = 32.dp.toPx()
                                            val holeH = 20.dp.toPx()
                                            val holeSpacing = 56.dp.toPx()
                                            val margin = 14.dp.toPx()

                                            var x = 16.dp.toPx()
                                            while (x < size.width) {
                                                drawRoundRect(color = Color.White.copy(alpha = 0.8f), topLeft = Offset(x, margin), size = Size(holeW, holeH), cornerRadius = CornerRadius(6f))
                                                drawRoundRect(color = Color.White.copy(alpha = 0.8f), topLeft = Offset(x, size.height - margin - holeH), size = Size(holeW, holeH), cornerRadius = CornerRadius(6f))
                                                x += holeSpacing
                                            }
                                        },
                                    contentAlignment = Alignment.Center
                                ) {
                                    Row(
                                        horizontalArrangement = Arrangement.spacedBy(cellSpacing),
                                        verticalAlignment = Alignment.CenterVertically,
                                        modifier = Modifier.padding(horizontal = rowMargin)
                                    ) {
                                        rowPosters.forEachIndexed { i, p ->
                                            StoryBackdrop(
                                                url = p.backdropPath ?: p.posterPath,
                                                onResolved = { onPosterResolved?.invoke((rIndex * cols) + i) },
                                                modifier = Modifier
                                                    .width(finalCellW)
                                                    .clip(RoundedCornerShape(8.dp))
                                            )
                                        }
                                        // Padding for incomplete rows so the sizing stays perfectly consistent
                                        repeat(cols - rowPosters.size) {
                                            Spacer(modifier = Modifier.width(finalCellW))
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(56.dp))

            StoryTitleBlock(watchlist, accent)

            Spacer(modifier = Modifier.height(56.dp))

            StoryFooter()
        }
    }
}

/**
 * 3D Isometric VHS / Book Box
 * Combines a custom drawBehind path extrusion with a custom Shape for an accurate 3D shadow.
 */
@Composable
private fun VHSBox3D(
    posterUrl: String?,
    onResolved: (() -> Unit)?,
    modifier: Modifier = Modifier,
    useBackdrop: Boolean = false
) {
    val depthX = 48.dp
    val depthY = 32.dp

    BoxWithConstraints(modifier = modifier) {
        val w = maxWidth - depthX
        val h = maxHeight - depthY

        val density = LocalDensity.current
        val pxDepthX = with(density) { depthX.toPx() }
        val pxDepthY = with(density) { depthY.toPx() }
        val pxW = with(density) { w.toPx() }
        val pxH = with(density) { h.toPx() }

        // We create a Shape that matches the exact perimeter of the 3D box so the shadow is perfect
        val boxShape = remember(pxDepthX, pxDepthY, pxW, pxH) {
            object : Shape {
                override fun createOutline(size: Size, layoutDirection: LayoutDirection, density: Density): Outline {
                    val path = Path().apply {
                        moveTo(0f, pxDepthY)
                        lineTo(pxDepthX, 0f)
                        lineTo(pxDepthX + pxW, 0f)
                        lineTo(pxDepthX + pxW, pxH)
                        lineTo(pxW, pxH + pxDepthY)
                        lineTo(0f, pxH + pxDepthY)
                        close()
                    }
                    return Outline.Generic(path)
                }
            }
        }

        Box(
            modifier = Modifier
                .fillMaxSize()
                .graphicsLayer {
                    shadowElevation = 32f
                    shape = boxShape
                    clip = false
                }
                .drawBehind {
                    // Left Spine (Black Plastic / Cover binding)
                    val spinePath = Path().apply {
                        moveTo(0f, pxDepthY)
                        lineTo(pxDepthX, 0f)
                        lineTo(pxDepthX, pxH)
                        lineTo(0f, pxH + pxDepthY)
                        close()
                    }
                    drawPath(spinePath, Color(0xFF111111))

                    // Spine Label (White Sticker)
                    val labelPath = Path().apply {
                        val labelTop = pxH * 0.15f
                        val labelBottom = pxH * 0.85f
                        moveTo(0f, labelTop + pxDepthY)
                        lineTo(pxDepthX, labelTop)
                        lineTo(pxDepthX, labelBottom)
                        lineTo(0f, labelBottom + pxDepthY)
                        close()
                    }
                    drawPath(labelPath, Color(0xFFEEEEEE))

                    // Bottom Side (Black Plastic / Pages)
                    val bottomPath = Path().apply {
                        moveTo(0f, pxH + pxDepthY)
                        lineTo(pxDepthX, pxH)
                        lineTo(pxDepthX + pxW, pxH)
                        lineTo(pxW, pxH + pxDepthY)
                        close()
                    }
                    drawPath(bottomPath, Color(0xFF222222))
                }
        ) {
            // Front Cover (Poster) Offset to the right
            Box(
                modifier = Modifier
                    .offset(x = depthX, y = 0.dp)
                    .width(w)
                    .height(h)
                    .background(Color.White) // Acts as the white border/sleeve
                    .padding(4.dp) // Creates a tiny white border like a standard VHS slipcase
            ) {
                if (posterUrl != null) {
                    AsyncImage(
                        model = if (useBackdrop) fullBleedUrl(posterUrl) else posterUrl(posterUrl, "w780"),
                        contentDescription = null,
                        contentScale = ContentScale.Crop,
                        modifier = Modifier.fillMaxSize(),
                        onState = { state ->
                            if (state is AsyncImagePainter.State.Success || state is AsyncImagePainter.State.Error) {
                                onResolved?.invoke()
                            }
                        }
                    )
                } else {
                    LaunchedEffect(Unit) { onResolved?.invoke() }
                    Box(modifier = Modifier.fillMaxSize().background(Color.DarkGray))
                }
            }
        }
    }
}

/**
 * VHS Retro Layout: a smooth book-like 3D cover with the top-ranked backdrops
 * stacked on its front face, over a retro background.
 */
@Composable
private fun VHSRetroLayout(
    watchlist: WatchlistDto,
    items: List<WatchlistMediaItemDto>,
    accent: Color,
    onPosterResolved: ((Int) -> Unit)?
) {
    val tapes = items.take(4)
    val hero = tapes.firstOrNull()
    val heroUrl = hero?.backdropPath ?: hero?.posterPath

    Box(modifier = Modifier.fillMaxSize()) {
        // Blurred Background
        if (heroUrl != null) {
            AsyncImage(
                model = fullBleedUrl(heroUrl),
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize().blur(8.dp)
            )
        } else {
            Box(modifier = Modifier.fillMaxSize().background(Color(0xFF0E0E13)))
        }

        // Darken the blurred background (no scanlines so the background image
        // stays clear/clean).
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(Color.Black.copy(alpha = 0.6f))
        )

        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(72.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            StoryHeader()

            Spacer(modifier = Modifier.weight(1f))

            VHSBookCover(tapes, watchlist.itemCount, accent, onPosterResolved)

            Spacer(modifier = Modifier.height(36.dp))

            // Retro tracking box
            Box(
                modifier = Modifier
                    .background(Color.Black, RoundedCornerShape(4.dp))
                    .border(2.dp, Color.White.copy(alpha = 0.5f), RoundedCornerShape(4.dp))
                    .padding(horizontal = 24.dp, vertical = 8.dp)
            ) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        text = "PLAY",
                        fontFamily = StoryFonts.monoBold(),
                        fontSize = 32.sp,
                        color = Color.White,
                        fontWeight = FontWeight.Bold
                    )
                    Canvas(modifier = Modifier.size(16.dp)) {
                        val path = Path().apply {
                            moveTo(0f, 0f)
                            lineTo(size.width, size.height / 2f)
                            lineTo(0f, size.height)
                            close()
                        }
                        drawPath(path, Color.White)
                    }
                    Text(
                        text = "   SP",
                        fontFamily = StoryFonts.monoBold(),
                        fontSize = 32.sp,
                        color = Color.White,
                        fontWeight = FontWeight.Bold
                    )
                }
            }

            Spacer(modifier = Modifier.weight(1f))

            StoryTitleBlock(watchlist, accent)

            Spacer(modifier = Modifier.height(56.dp))

            StoryFooter()
        }
    }
}

/**
 * One smooth book-like cover: a single VHSBox3D whose front face carries a
 * clean, non-overlapping stack of up to 4 backdrop cards above a full-width
 * "N MOVIE COLLECTION" strip. Sized to stay comfortably inside the frame.
 */
@Composable
private fun VHSBookCover(
    tapes: List<WatchlistMediaItemDto>,
    totalCount: Int,
    accent: Color,
    onPosterResolved: ((Int) -> Unit)?
) {
    BoxWithConstraints(
        modifier = Modifier.fillMaxWidth(),
        contentAlignment = Alignment.Center
    ) {
        val depthX = 48.dp
        val depthY = 32.dp
        val n = tapes.size
        val denom = n.coerceAtLeast(1)
        val stripH = 52.dp
        // No padding/gaps: cards sit flush under the label and flush at the bottom.
        val topPad = 0.dp
        val bottomPad = 0.dp
        val gap = 0.dp
        // Squatter 21:9 "banner" cards keep the stacked cover height in check.
        val cardAspect = 21f / 9f

        // The front carries the full-width strip plus n full-width backdrop cards,
        // so the cover size adapts to fit them while staying inside the frame.
        val maxCoverH = (maxHeight - 520.dp).coerceAtLeast(260.dp)
        val coverW = minOf(
            maxWidth * 0.6f,
            (maxCoverH - stripH - topPad - bottomPad - gap * (n - 1).coerceAtLeast(0)) *
                (cardAspect / denom)
        )
        val coverH = coverW * (1f / cardAspect) * denom +
            stripH + topPad + bottomPad + gap * (n - 1).coerceAtLeast(0)

        Box(
            modifier = Modifier
                .rotate(-6f)
                .offset(y = 6.dp)
        ) {
            // The smooth 3D cover (unchanged tape rendering), plain front.
            VHSBox3D(
                posterUrl = null,
                onResolved = null,
                modifier = Modifier
                    .width(coverW + depthX)
                    .height(coverH + depthY)
            )

            // Backdrop stack + count strip pinned to the front face.
            Box(
                modifier = Modifier
                    .offset(x = depthX)
                    .width(coverW)
                    .height(coverH),
                contentAlignment = Alignment.Center
            ) {
                BackdropStack(tapes, totalCount, accent, onPosterResolved, cardAspect)
            }
        }
    }
}

/**
 * A full-width "N MOVIE COLLECTION" strip on top of full-width, square-cornered
 * 16:9 backdrop cards that fill the front face of the cover.
 */
@Composable
private fun BackdropStack(
    tapes: List<WatchlistMediaItemDto>,
    totalCount: Int,
    accent: Color,
    onPosterResolved: ((Int) -> Unit)?,
    cardAspect: Float = 21f / 9f
) {
    BoxWithConstraints(
        modifier = Modifier.fillMaxSize()
    ) {
        val n = tapes.size
        // No padding around the stack: the first card touches the label strip
        // above it and the last card runs flush to the bottom of the cover.
        val topPad = 0.dp
        val bottomPad = 0.dp
        // No gap: backdrops stack edge-to-edge with no seam between them.
        val gap = 0.dp

        Column(
            modifier = Modifier.fillMaxSize(),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            // "N MOVIE COLLECTION" strip spanning the full cover width, on top.
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(accent)
                    .padding(vertical = 12.dp)
            ) {
                Text(
                    text = "${if (totalCount > n) totalCount else n} MOVIE COLLECTION",
                    fontFamily = StoryFonts.monoBold(),
                    fontWeight = FontWeight.Black,
                    fontSize = 24.sp,
                    letterSpacing = 3.sp,
                    color = Color.White,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.fillMaxWidth()
                )
            }

            Box(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .padding(top = topPad, bottom = bottomPad),
                contentAlignment = Alignment.Center
            ) {
                // Cards span the full cover width, edge to edge.
                Column(
                    verticalArrangement = Arrangement.spacedBy(gap),
                    horizontalAlignment = Alignment.CenterHorizontally
                ) {
                    tapes.forEachIndexed { index, item ->
                        StoryBackdrop(
                            url = item.backdropPath ?: item.posterPath,
                            onResolved = { onPosterResolved?.invoke(index) },
                            rounded = false,
                            aspect = cardAspect,
                            modifier = Modifier.fillMaxWidth()
                        )
                    }
                }
            }
        }
    }
}

/**
 * Collage variant: up to four posters arranged in a grid.
 */
@Composable
private fun CollagePosters(
    posters: List<WatchlistMediaItemDto>,
    onPosterResolved: ((Int) -> Unit)?
) {
    val spacing = 16.dp

    BoxWithConstraints(
        modifier = Modifier.fillMaxSize(),
        contentAlignment = Alignment.Center
    ) {
        val gw = maxWidth
        val gh = maxHeight

        when (posters.size) {
            1 -> StoryPoster(
                url = posters[0].posterPath,
                onResolved = { onPosterResolved?.invoke(0) },
                modifier = Modifier.width(minOf(gw, gh * 0.66f))
            )

            2 -> Row(
                horizontalArrangement = Arrangement.spacedBy(spacing, Alignment.CenterHorizontally),
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.fillMaxWidth()
            ) {
                val w = minOf((gw - spacing) / 2f, gh * 0.66f)
                StoryPoster(
                    url = posters[0].posterPath,
                    onResolved = { onPosterResolved?.invoke(0) },
                    modifier = Modifier.width(w)
                )
                StoryPoster(
                    url = posters[1].posterPath,
                    onResolved = { onPosterResolved?.invoke(1) },
                    modifier = Modifier.width(w)
                )
            }

            3 -> {
                val rightW = minOf((gw - spacing) * 0.4545f, (gh - spacing) * 0.33f)
                val leftW = minOf((gw - spacing) - rightW, gh * 0.66f)
                Row(
                    horizontalArrangement = Arrangement.spacedBy(spacing, Alignment.CenterHorizontally),
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    StoryPoster(
                        url = posters[0].posterPath,
                        onResolved = { onPosterResolved?.invoke(0) },
                        modifier = Modifier.width(leftW)
                    )
                    Column(verticalArrangement = Arrangement.spacedBy(spacing)) {
                        StoryPoster(
                            url = posters[1].posterPath,
                            onResolved = { onPosterResolved?.invoke(1) },
                            modifier = Modifier.width(rightW)
                        )
                        StoryPoster(
                            url = posters[2].posterPath,
                            onResolved = { onPosterResolved?.invoke(2) },
                            modifier = Modifier.width(rightW)
                        )
                    }
                }
            }

            4 -> {
                val cellW = minOf((gw - spacing) / 2f, (gh - spacing) / 2f * 0.66f)
                Row(
                    horizontalArrangement = Arrangement.spacedBy(spacing, Alignment.CenterHorizontally),
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(verticalArrangement = Arrangement.spacedBy(spacing)) {
                        StoryPoster(
                            url = posters[0].posterPath,
                            onResolved = { onPosterResolved?.invoke(0) },
                            modifier = Modifier.width(cellW)
                        )
                        StoryPoster(
                            url = posters[2].posterPath,
                            onResolved = { onPosterResolved?.invoke(2) },
                            modifier = Modifier.width(cellW)
                        )
                    }
                    Column(verticalArrangement = Arrangement.spacedBy(spacing)) {
                        StoryPoster(
                            url = posters[1].posterPath,
                            onResolved = { onPosterResolved?.invoke(1) },
                            modifier = Modifier.width(cellW)
                        )
                        StoryPoster(
                            url = posters[3].posterPath,
                            onResolved = { onPosterResolved?.invoke(3) },
                            modifier = Modifier.width(cellW)
                        )
                    }
                }
            }

            else -> {
                val cols = 3
                val rows = (posters.size + cols - 1) / cols
                val cellW = minOf(
                    (gw - spacing * (cols - 1)) / cols,
                    (gh - spacing * (rows - 1)) / rows * 0.66f
                )
                Row(
                    horizontalArrangement = Arrangement.spacedBy(spacing, Alignment.CenterHorizontally),
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    for (c in 0 until cols) {
                        Column(verticalArrangement = Arrangement.spacedBy(spacing)) {
                            for (r in 0 until rows) {
                                val idx = r * cols + c
                                if (idx < posters.size) {
                                    StoryPoster(
                                        url = posters[idx].posterPath,
                                        onResolved = { onPosterResolved?.invoke(idx) },
                                        modifier = Modifier.width(cellW)
                                    )
                                } else {
                                    Spacer(modifier = Modifier.width(cellW))
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

/**
 * Fan variant: posters stacked like a hand of cards with slight rotations.
 */
@Composable
private fun FanPosters(
    posters: List<WatchlistMediaItemDto>,
    onPosterResolved: ((Int) -> Unit)?
) {
    val fanPosters = posters.take(4)
    val count = fanPosters.size.coerceAtLeast(1)

    BoxWithConstraints(
        modifier = Modifier.fillMaxSize(),
        contentAlignment = Alignment.Center
    ) {
        val gw = maxWidth
        val gh = maxHeight
        val topPad = 40.dp

        // Cards overlap like a hand of cards; the step is a fixed fraction of the
        // card width so fewer cards produce wider cards that fill the frame.
        val stepFraction = 0.28f
        // Rotated cards extend beyond their unrotated footprint; a single card is
        // not rotated so it can use the full width.
        val bboxFactor = if (count == 1) 1f else 1.35f

        val maxW = gw / ((count - 1) * stepFraction + bboxFactor)
        val maxH = (gh - topPad) * 0.66f
        val cardWidth = minOf(maxW, maxH)
        val step = cardWidth * stepFraction
        val maxAngle = when (count) {
            1, 2 -> 8f
            3 -> 12f
            else -> 16f
        }

        Box(
            modifier = Modifier.fillMaxWidth(),
            contentAlignment = Alignment.Center
        ) {
            fanPosters.forEachIndexed { index, poster ->
                val t = if (count == 1) 0.5f else index / (count - 1f)
                val angle = -maxAngle + t * 2 * maxAngle
                val xOff = (index - (count - 1) / 2f) * step.value

                StoryPoster(
                    url = poster.posterPath,
                    onResolved = { onPosterResolved?.invoke(index) },
                    modifier = Modifier
                        .width(cardWidth)
                        .padding(top = topPad)
                        .rotate(angle)
                        .offset(x = xOff.dp)
                        .graphicsLayer {
                            shadowElevation = 32f
                            shape = RoundedCornerShape(28.dp)
                            clip = true
                        }
                )
            }
        }
    }
}

/**
 * Hero variant: the first poster full-bleed behind a scrim, with the title
 * block anchored to the bottom.
 */
@Composable
private fun HeroLayout(
    watchlist: WatchlistDto,
    posters: List<WatchlistMediaItemDto>,
    accent: Color,
    onPosterResolved: ((Int) -> Unit)?
) {
    // Prefer the landscape backdrop - it fills the 9:16 canvas far better than a
    // portrait poster when cropped full-bleed.
    val first = posters.firstOrNull()
    val heroUrl = first?.backdropPath ?: first?.posterPath

    Box(modifier = Modifier.fillMaxSize()) {
        if (heroUrl != null) {
            AsyncImage(
                model = fullBleedUrl(heroUrl),
                contentDescription = null,
                contentScale = ContentScale.Crop,
                onState = { state ->
                    if (state is AsyncImagePainter.State.Success || state is AsyncImagePainter.State.Error) {
                        onPosterResolved?.invoke(0)
                    }
                },
                modifier = Modifier.fillMaxSize()
            )
        } else {
            LaunchedEffect(Unit) { onPosterResolved?.invoke(0) }
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(
                        Brush.verticalGradient(
                            colors = listOf(accent.copy(alpha = 0.6f), Color(0xFF0E0E13))
                        )
                    )
            )
        }

        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(
                    Brush.verticalGradient(
                        colors = listOf(
                            Color.Black.copy(alpha = 0.45f),
                            Color.Transparent,
                            Color.Black.copy(alpha = 0.55f),
                            Color.Black.copy(alpha = 0.9f)
                        )
                    )
                )
        )

        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(72.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            StoryHeader()

            Spacer(modifier = Modifier.weight(1f))

            StoryTitleBlock(watchlist, accent)

            val firstItem = posters.firstOrNull()
            val year = firstItem?.releaseYear
            val rating = firstItem?.voteAverage?.takeIf { it > 0.0 }

            if (year != null || rating != null) {
                Spacer(modifier = Modifier.height(16.dp))
                Box(
                    modifier = Modifier
                        .clip(RoundedCornerShape(100.dp))
                        .background(Color.White.copy(alpha = 0.15f))
                        .padding(horizontal = 20.dp, vertical = 8.dp)
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        if (year != null) {
                            Text(
                                text = year.toString(),
                                style = MaterialTheme.typography.labelMedium.copy(
                                    fontSize = 24.sp,
                                    fontFamily = StoryFonts.label()
                                ),
                                color = Color.White.copy(alpha = 0.9f),
                                fontWeight = FontWeight.Black
                            )
                        }
                        if (year != null && rating != null) {
                            Text(
                                text = "·",
                                style = MaterialTheme.typography.labelMedium.copy(
                                    fontSize = 24.sp,
                                    fontFamily = StoryFonts.label()
                                ),
                                color = Color.White.copy(alpha = 0.6f),
                                fontWeight = FontWeight.Black
                            )
                        }
                        if (rating != null) {
                            val whole = rating.toInt()
                            val frac = ((rating - whole) * 10).toInt()
                            StarIcon(modifier = Modifier.size(20.dp), color = Color(0xFFFFD700))
                            Text(
                                text = "$whole.$frac",
                                style = MaterialTheme.typography.labelMedium.copy(
                                    fontSize = 24.sp,
                                    fontFamily = StoryFonts.label()
                                ),
                                color = Color.White.copy(alpha = 0.9f),
                                fontWeight = FontWeight.Black
                            )
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(56.dp))

            StoryFooter()
        }
    }
}

@Composable
private fun StoryHeader() {
    Box(
        modifier = Modifier
            .background(Color.Black.copy(alpha = 0.5f), RoundedCornerShape(8.dp))
            .padding(horizontal = 16.dp, vertical = 6.dp)
    ) {
        Text(
            text = "BINGEWISE",
            style = MaterialTheme.typography.labelMedium.copy(
                fontSize = 28.sp,
                letterSpacing = 12.sp,
                fontFamily = StoryFonts.label()
            ),
            color = Color.White.copy(alpha = 0.95f),
            fontWeight = FontWeight.Black
        )
    }
}

@Composable
private fun StoryTitleBlock(watchlist: WatchlistDto, accent: Color) {
    val name = watchlist.name
    val nameLen = name.length

    // Adaptively scale font size based on character count
    val fontSize = when {
        nameLen > 60 -> 42.sp
        nameLen > 40 -> 52.sp
        nameLen > 25 -> 62.sp
        else -> 68.sp
    }
    val maxLines = if (nameLen > 40) 3 else 2

    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        modifier = Modifier
            .background(Color.Black.copy(alpha = 0.5f), RoundedCornerShape(12.dp))
            .padding(horizontal = 24.dp, vertical = 20.dp)
    ) {
        Text(
            text = name,
            style = MaterialTheme.typography.headlineMedium.copy(
                fontSize = fontSize,
                lineHeight = (fontSize.value * 1.05f).sp,
                fontFamily = StoryFonts.headline()
            ),
            fontWeight = FontWeight.Black,
            color = Color.White,
            textAlign = TextAlign.Center,
            maxLines = maxLines,
            overflow = TextOverflow.Ellipsis
        )

        val description = watchlist.description
        if (!description.isNullOrBlank()) {
            Spacer(modifier = Modifier.height(20.dp))
            val descFontSize = if (nameLen > 40) 28.sp else 32.sp
            Text(
                text = description,
                style = MaterialTheme.typography.bodyMedium.copy(
                    fontSize = descFontSize,
                    fontFamily = StoryFonts.body(),
                    lineHeight = (descFontSize.value * 1.3f).sp
                ),
                color = Color.White.copy(alpha = 0.85f),
                textAlign = TextAlign.Center,
                maxLines = if (nameLen > 50) 2 else 3,
                overflow = TextOverflow.Ellipsis
            )
        }

        if (watchlist.itemCount > 1) {
            Spacer(modifier = Modifier.height(28.dp))

            Box(
                modifier = Modifier
                    .clip(RoundedCornerShape(100.dp))
                    .background(accent.copy(alpha = 0.85f))
                    .padding(horizontal = 36.dp, vertical = 14.dp)
            ) {
                Text(
                    text = "${watchlist.itemCount} TITLES",
                    style = MaterialTheme.typography.labelLarge.copy(
                        fontSize = 28.sp,
                        letterSpacing = 4.sp,
                        fontFamily = StoryFonts.label()
                    ),
                    color = Color.White,
                    fontWeight = FontWeight.Black
                )
            }
        }
    }
}

@Composable
private fun StoryFooter() {
    Box(
        modifier = Modifier
            .background(Color.Black.copy(alpha = 0.5f), RoundedCornerShape(8.dp))
            .padding(horizontal = 16.dp, vertical = 6.dp)
    ) {
        Text(
            text = "Check out this watchlist on BingeWise".uppercase(),
            style = MaterialTheme.typography.labelLarge.copy(
                fontSize = 22.sp,
                fontFamily = StoryFonts.label(),
                letterSpacing = 4.sp
            ),
            color = Color.White.copy(alpha = 0.7f),
            fontWeight = FontWeight.Black,
            textAlign = TextAlign.Center
        )
    }
}

@Composable
private fun EmptyPosterArea(watchlist: WatchlistDto, accent: Color) {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(28.dp))
            .background(accent.copy(alpha = 0.4f)),
        contentAlignment = Alignment.Center
    ) {
        Text(
            text = watchlist.name,
            color = Color.White,
            style = MaterialTheme.typography.displaySmall.copy(
                fontSize = 80.sp,
                fontFamily = StoryFonts.headline()
            ),
            fontWeight = FontWeight.Black,
            textAlign = TextAlign.Center,
            modifier = Modifier.padding(48.dp)
        )
    }
}

/**
 * A single rounded poster cell. Reports resolution (success, error or no URL)
 * via [onResolved] so capture can wait for all images.
 */
@Composable
private fun StoryPoster(
    url: String?,
    modifier: Modifier = Modifier,
    ratio: Float? = 0.66f,
    contentScale: ContentScale = ContentScale.Crop,
    onResolved: (() -> Unit)? = null
) {
    val boxModifier = if (ratio != null) modifier.aspectRatio(ratio) else modifier

    Box(
        modifier = boxModifier
            .clip(RoundedCornerShape(12.dp))
            .background(Color.White.copy(alpha = 0.08f)),
        contentAlignment = Alignment.Center
    ) {
        if (url != null) {
            AsyncImage(
                model = posterUrl(url, "w780"),
                contentDescription = null,
                contentScale = contentScale,
                alignment = Alignment.Center,
                onState = { state ->
                    if (state is AsyncImagePainter.State.Success || state is AsyncImagePainter.State.Error) {
                        onResolved?.invoke()
                    }
                },
                modifier = Modifier.fillMaxSize()
            )
        } else {
            LaunchedEffect(Unit) { onResolved?.invoke() }
            Text(
                text = "?",
                style = MaterialTheme.typography.displaySmall.copy(fontSize = 80.sp),
                color = Color.White.copy(alpha = 0.3f),
                fontWeight = FontWeight.Black

            )
        }
    }
}

/**
 * A single landscape backdrop cell (16:9). Falls back to the poster path when
 * no backdrop exists. Reports resolution via [onResolved] so capture can wait
 * for all images.
 */
@Composable
private fun StoryBackdrop(
    url: String?,
    modifier: Modifier = Modifier,
    onResolved: (() -> Unit)? = null,
    rounded: Boolean = true,
    aspect: Float = 16f / 9f
) {
    val corner = if (rounded) RoundedCornerShape(16.dp) else RoundedCornerShape(0.dp)
    Box(
        modifier = modifier
            .aspectRatio(aspect)
            .clip(corner)
            .background(Color.White.copy(alpha = 0.08f))
            .then(if (rounded) Modifier.border(2.dp, Color.White.copy(alpha = 0.12f), corner) else Modifier),
        contentAlignment = Alignment.Center
    ) {
        if (url != null) {
            AsyncImage(
                model = fullBleedUrl(url),
                contentDescription = null,
                contentScale = ContentScale.Crop,
                onState = { state ->
                    if (state is AsyncImagePainter.State.Success || state is AsyncImagePainter.State.Error) {
                        onResolved?.invoke()
                    }
                },
                modifier = Modifier.fillMaxSize()
            )
        } else {
            LaunchedEffect(Unit) { onResolved?.invoke() }
            Text(
                text = "?",
                style = MaterialTheme.typography.displaySmall.copy(fontSize = 80.sp),
                color = Color.White.copy(alpha = 0.3f),
                fontWeight = FontWeight.Black
            )
        }
    }
}

private fun posterUrl(path: String, size: String = "w500"): String =
    "https://image.tmdb.org/t/p/$size$path"

private fun fullBleedUrl(path: String): String = posterUrl(path, "w1280")

@Composable
fun rememberStoryCardRenderer(): StoryCardRenderer {
    val graphicsLayer = rememberGraphicsLayer()
    return remember(graphicsLayer) { StoryCardRenderer(graphicsLayer) }
}

/** A capture and the bitmap it was encoded from. */
class CapturedCard(val bitmap: ImageBitmap, val png: ByteArray)

class StoryCardRenderer internal constructor(
    private val graphicsLayer: androidx.compose.ui.graphics.layer.GraphicsLayer
) {
    val graphicsLayerModifier: Modifier
        get() = Modifier.drawWithContent {
            graphicsLayer.record(size = this.size.toIntSize()) {
                this@drawWithContent.drawContent()
            }
            drawLayer(graphicsLayer)
        }

    /**
     * Renders the layer once and returns both the encoded PNG and the bitmap it
     * came from, so previews can paint that bitmap instead of decoding the PNG
     * back into an identical one.
     */
    suspend fun captureToPng(): CapturedCard {
        val bitmap = graphicsLayer.toImageBitmap()
        val png = encodePng(bitmap) ?: error("PNG encoding returned no image")
        return CapturedCard(bitmap, png)
    }
}

@Composable
private fun StarIcon(modifier: Modifier = Modifier, color: Color = Color(0xFFFFD700)) {
    Canvas(modifier = modifier) {
        val path = Path().apply {
            val cx = size.width / 2f
            val cy = size.height / 2f
            val outerR = size.width / 2f
            val innerR = outerR * 0.42f
            for (i in 0 until 10) {
                val r = if (i % 2 == 0) outerR else innerR
                val angle = (i * 36 - 90) * (PI / 180.0)
                val x = cx + r * cos(angle).toFloat()
                val y = cy + r * sin(angle).toFloat()
                if (i == 0) moveTo(x, y) else lineTo(x, y)
            }
            close()
        }
        drawPath(path, color = color)
    }
}