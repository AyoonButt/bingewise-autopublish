package com.bingewise.mkt.data

import com.bingewise.mkt.local.model.GeneratedAsset
import com.bingewise.mkt.model.PlatformPreset

fun coverSnapshotFor(assets: List<GeneratedAsset>, platform: PlatformPreset): GeneratedAsset? =
    assets.firstOrNull { it.cardRole == "cover" && it.platform.equals(platform.label, ignoreCase = true) }

fun bufferProfileFor(profiles: List<BufferProfile>, platform: PlatformPreset): BufferProfile? =
    profiles.firstOrNull { it.service.equals(platform.bufferService, ignoreCase = true) }

private val FRAME_ROLES = setOf("cover", "body", "cta")

/** All captured frames for a platform in play order (cover → bodies → cta). */
fun frameAssetsFor(assets: List<GeneratedAsset>, platform: PlatformPreset): List<GeneratedAsset> =
    assets
        .filter { it.cardRole in FRAME_ROLES && it.platform.equals(platform.label, ignoreCase = true) }
        .sortedBy { it.frameIndex }

/**
 * Frames actually sent to Buffer: multi-image everywhere except Pinterest
 * (single pin image — cover only).
 */
fun assetsToSend(assets: List<GeneratedAsset>, platform: PlatformPreset): List<GeneratedAsset> {
    val ordered = frameAssetsFor(assets, platform)
    return if (platform == PlatformPreset.PINTEREST) ordered.take(1) else ordered
}
