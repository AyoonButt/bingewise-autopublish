package com.bingewise.mkt.runs

import com.bingewise.mkt.local.model.LocalWatchlistItem
import com.bingewise.mkt.local.model.SocialPostRun

fun itemsForRun(run: SocialPostRun, allItems: List<LocalWatchlistItem>): List<LocalWatchlistItem> =
    if (run.itemIds.isEmpty()) allItems
    else run.itemIds.mapNotNull { id -> allItems.find { it.id == id } }
