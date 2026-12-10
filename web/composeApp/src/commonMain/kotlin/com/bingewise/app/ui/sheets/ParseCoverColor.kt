package com.bingewise.app.ui.sheets

import androidx.compose.ui.graphics.Color

private val OrangeAccent = Color(0xFFFF6D00)

/**
 * Parse a hex color string (e.g. "#FF5722") into a Compose Color.
 * Mirrors the original app's implementation so cover colors resolve identically.
 */
fun parseCoverColor(hex: String?): Color {
    val value = hex?.trim()?.removePrefix("#") ?: return OrangeAccent
    return try {
        when (value.length) {
            6 -> Color(("FF" + value).toLong(16))
            8 -> Color(value.toLong(16))
            else -> OrangeAccent
        }
    } catch (e: Exception) {
        OrangeAccent
    }
}

/**
 * Convert a Compose Color to a hex string (e.g. "#FF5722").
 */
fun Color.toHex(): String {
    val a = (alpha * 255).toInt().toString(16).padStart(2, '0')
    val r = (red * 255).toInt().toString(16).padStart(2, '0')
    val g = (green * 255).toInt().toString(16).padStart(2, '0')
    val b = (blue * 255).toInt().toString(16).padStart(2, '0')
    return "#$a$r$g$b".uppercase()
}

/**
 * Watchlist accent palette — matches AdvancedRecommendationApp's BingeWiseColors.WatchlistPalette.
 * Used for color pickers when creating/editing watchlists.
 */
val WatchlistPalette = listOf(
    Color(0xFFFF6D00), // Orange (Default)
    Color(0xFFE53935), // Red
    Color(0xFFD81B60), // Pink
    Color(0xFF8E24AA), // Purple
    Color(0xFF5E35B1), // Deep Purple
    Color(0xFF3949AB), // Indigo
    Color(0xFF1E88E5), // Blue
    Color(0xFF039BE5), // Light Blue
    Color(0xFF00ACC1), // Cyan
    Color(0xFF00897B), // Teal
    Color(0xFF43A047), // Green
    Color(0xFF7CB342), // Light Green
    Color(0xFFC0CA33), // Lime
    Color(0xFFFDD835), // Yellow
    Color(0xFFFFB300), // Amber
    Color(0xFFFB8C00), // Dark Orange
    Color(0xFF6D4C41), // Brown
    Color(0xFF757575), // Grey
    Color(0xFF546E7A), // Blue Grey
)