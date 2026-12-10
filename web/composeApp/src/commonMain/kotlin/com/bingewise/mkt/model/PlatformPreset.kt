package com.bingewise.mkt.model

enum class PlatformPreset(
    val label: String,
    val width: Int,
    val height: Int,
    val hint: String,
    /** `service` value Buffer returns for this channel in profiles.json. */
    val bufferService: String
) {
    PINTEREST("Pinterest", 1000, 1500, "2:3 pin (1000x1500)", "pinterest"),
    INSTAGRAM("Instagram", 1080, 1350, "4:5 feed carousel (1080x1350)", "instagram"),
    TIKTOK("TikTok", 1080, 1920, "9:16 photo mode (1080x1920)", "tiktok");

    companion object {
        fun fromLabel(label: String): PlatformPreset? =
            entries.find { it.label.equals(label, ignoreCase = true) }
    }
}
