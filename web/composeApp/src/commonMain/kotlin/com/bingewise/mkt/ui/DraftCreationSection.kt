package com.bingewise.mkt.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.Checkbox
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.bingewise.mkt.local.db.StudioDb
import com.bingewise.mkt.local.db.WatchlistRepo
import com.bingewise.mkt.local.model.LocalWatchlistItem
import com.bingewise.mkt.model.StoryCardVariant
import com.bingewise.mkt.runs.PostFormat
import com.bingewise.mkt.runs.RunService
import kotlinx.coroutines.launch

/**
 * Dedicated draft creation UI. Shows all watchlist items with checkboxes for selection
 * and up/down arrows for reordering. Includes format picker and create button.
 *
 * Accessible from ListManager or directly from pipeline tabs.
 */
@Composable
fun DraftCreationSection(
    db: StudioDb,
    watchlistId: Long,
    onCreated: () -> Unit,
    onCancel: () -> Unit
) {
    val scope = rememberCoroutineScope()
    var watchlistName by remember { mutableStateOf("") }
    var allItems by remember { mutableStateOf<List<LocalWatchlistItem>>(emptyList()) }
    var selectedIds by remember { mutableStateOf<Set<Long>>(emptySet()) }
    var orderedIds by remember { mutableStateOf<List<Long>>(emptyList()) }
    var selectedFormats by remember { mutableStateOf<Set<PostFormat>>(emptySet()) }
    var selectedCoverVariants by remember { mutableStateOf<Map<PostFormat, StoryCardVariant>>(emptyMap()) }
    var selectedPlatforms by remember { mutableStateOf<Map<PostFormat, com.bingewise.mkt.model.PlatformPreset>>(emptyMap()) }
    var busy by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf<String?>(null) }

    // Copy text editing state — per-format custom copy
    var customCopy by remember { mutableStateOf<Map<PostFormat, com.bingewise.mkt.runs.CopyLines>>(emptyMap()) }
    var editingCopyFormat by remember { mutableStateOf<PostFormat?>(null) }

    // Helper to get or create default CopyLines for a format
    fun getCopyForFormat(format: PostFormat): com.bingewise.mkt.runs.CopyLines {
        return customCopy[format] ?: com.bingewise.mkt.runs.CopyLines(
            eyebrow = "WATCHLIST · ${watchlistName.uppercase()}",
            headline = "${watchlistName} picks",
            cta = "Open the full watchlist"
        )
    }

    // Load watchlist data
    androidx.compose.runtime.LaunchedEffect(watchlistId) {
        WatchlistRepo(db).get(watchlistId)?.let { watchlistName = it.name }
        val items = WatchlistRepo(db).itemsFor(watchlistId)
        allItems = items
        // Default: all items selected, in their original order
        selectedIds = items.map { it.id }.toSet()
        orderedIds = items.map { it.id }
    }

    Card(Modifier.fillMaxWidth().padding(12.dp)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            // Header
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Text(
                    "Create Draft",
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold
                )
                OutlinedButton(onClick = onCancel) { Text("Cancel") }
            }
            Text(
                "Select items and choose formats for \"$watchlistName\"",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            HorizontalDivider()

            // Item picker
            Text(
                "Items (${selectedIds.size}/${allItems.size} selected)",
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.Medium
            )

            if (allItems.isEmpty()) {
                Text(
                    "No items in this watchlist.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            } else {
                // Select all / deselect all
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(
                        onClick = {
                            selectedIds = allItems.map { it.id }.toSet()
                            orderedIds = allItems.map { it.id }
                        }
                    ) { Text("Select all", style = MaterialTheme.typography.labelSmall) }
                    OutlinedButton(
                        onClick = {
                            selectedIds = emptySet()
                            orderedIds = emptyList()
                        }
                    ) { Text("Deselect all", style = MaterialTheme.typography.labelSmall) }
                }

                // Item list with checkboxes and reorder buttons
                LazyColumn(
                    modifier = Modifier.height(300.dp),
                    verticalArrangement = Arrangement.spacedBy(2.dp)
                ) {
                    itemsIndexed(orderedIds) { index, itemId ->
                        val item = allItems.find { it.id == itemId } ?: return@itemsIndexed
                        val isChecked = itemId in selectedIds
                        ItemPickerRow(
                            item = item,
                            index = index,
                            isChecked = isChecked,
                            canMoveUp = index > 0,
                            canMoveDown = index < orderedIds.lastIndex,
                            onCheckedChange = { checked ->
                                if (checked) {
                                    selectedIds = selectedIds + itemId
                                    // Insert after the last selected item, or at end
                                    val lastSelectedIdx = orderedIds.indexOfLast { it in selectedIds && it != itemId }
                                    val insertIdx = if (lastSelectedIdx >= 0) lastSelectedIdx + 1 else orderedIds.size
                                    val newOrdered = orderedIds.toMutableList()
                                    newOrdered.remove(itemId)
                                    newOrdered.add(insertIdx.coerceAtMost(newOrdered.size), itemId)
                                    orderedIds = newOrdered
                                } else {
                                    selectedIds = selectedIds - itemId
                                }
                            },
                            onMoveUp = {
                                if (index > 0) {
                                    val newOrdered = orderedIds.toMutableList()
                                    newOrdered.swap(index, index - 1)
                                    orderedIds = newOrdered
                                }
                            },
                            onMoveDown = {
                                if (index < orderedIds.lastIndex) {
                                    val newOrdered = orderedIds.toMutableList()
                                    newOrdered.swap(index, index + 1)
                                    orderedIds = newOrdered
                                }
                            }
                        )
                    }
                }
            }

            HorizontalDivider()

            // Format picker
            Text(
                "Formats",
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.Medium
            )
            FormatPicker(selectedFormats, selectedCoverVariants, selectedPlatforms,
                onFormatsChanged = { selectedFormats = it },
                onVariantsChanged = { selectedCoverVariants = it },
                onPlatformsChanged = { selectedPlatforms = it }
            )

            // Copy text editing
            if (selectedFormats.isNotEmpty()) {
                HorizontalDivider()
                Text(
                    "Copy text (optional — defaults are auto-generated)",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Medium
                )
                selectedFormats.forEach { format ->
                    val copy = getCopyForFormat(format)
                    val isEditing = editingCopyFormat == format
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Text(
                            format.name,
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.Medium,
                            modifier = Modifier.width(80.dp)
                        )
                        OutlinedButton(
                            onClick = {
                                editingCopyFormat = if (isEditing) null else format
                            },
                            modifier = Modifier.height(28.dp)
                        ) {
                            Text(if (isEditing) "Close" else "Edit copy", style = MaterialTheme.typography.labelSmall)
                        }
                    }
                    if (isEditing) {
                        Column(
                            modifier = Modifier.padding(start = 16.dp),
                            verticalArrangement = Arrangement.spacedBy(4.dp)
                        ) {
                            OutlinedTextField(
                                value = copy.eyebrow,
                                onValueChange = { customCopy = customCopy + (format to copy.copy(eyebrow = it)) },
                                label = { Text("Eyebrow") },
                                singleLine = true,
                                modifier = Modifier.fillMaxWidth()
                            )
                            OutlinedTextField(
                                value = copy.headline,
                                onValueChange = { customCopy = customCopy + (format to copy.copy(headline = it)) },
                                label = { Text("Headline") },
                                singleLine = true,
                                modifier = Modifier.fillMaxWidth()
                            )
                            if (format.needsCta) {
                                OutlinedTextField(
                                    value = copy.cta ?: "",
                                    onValueChange = { customCopy = customCopy + (format to copy.copy(cta = it.ifBlank { null })) },
                                    label = { Text("CTA text") },
                                    singleLine = true,
                                    modifier = Modifier.fillMaxWidth()
                                )
                            }
                        }
                    }
                }
            }

            // Create button
            Button(
                onClick = {
                    busy = true
                    status = null
                    scope.launch {
                        runCatching {
                            RunService(db).createForWatchlist(
                                watchlistId = watchlistId,
                                formats = selectedFormats.toList(),
                                selectedCoverVariants = selectedCoverVariants,
                                selectedPlatforms = selectedPlatforms,
                                selectedItemIds = orderedIds.filter { it in selectedIds },
                                customCopy = customCopy.ifEmpty { null }
                            )
                        }
                            .onSuccess {
                                status = "Drafts created."
                                onCreated()
                            }
                            .onFailure { status = "Failed: ${it.message}" }
                        busy = false
                    }
                },
                enabled = selectedFormats.isNotEmpty() && selectedIds.isNotEmpty() && !busy
            ) {
                Text(if (busy) "Creating…" else "Create drafts (${selectedIds.size} items)")
            }

            status?.let {
                Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            }
        }
    }
}

@Composable
private fun ItemPickerRow(
    item: LocalWatchlistItem,
    index: Int,
    isChecked: Boolean,
    canMoveUp: Boolean,
    canMoveDown: Boolean,
    onCheckedChange: (Boolean) -> Unit,
    onMoveUp: () -> Unit,
    onMoveDown: () -> Unit
) {
    Surface(
        shape = RoundedCornerShape(6.dp),
        color = if (isChecked) MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.3f) else Color.Transparent,
        border = BorderStroke(1.dp, if (isChecked) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant)
    ) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            Checkbox(
                checked = isChecked, 
                onCheckedChange = onCheckedChange,
                modifier = Modifier.size(20.dp)
            )
            Text(
                "${index + 1}.",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.width(24.dp)
            )
            Column(Modifier.weight(1f)) {
                Text(
                    item.title,
                    style = MaterialTheme.typography.bodySmall,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    color = if (isChecked) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant
                )
                if (item.tmdbId == 0) {
                    Text(
                        "unresolved",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.error
                    )
                }
            }
            // Move up/down buttons — more prominent
            Button(
                onClick = onMoveUp,
                enabled = canMoveUp,
                colors = ButtonDefaults.outlinedButtonColors(),
                border = BorderStroke(1.dp, if (canMoveUp) MaterialTheme.colorScheme.outline else MaterialTheme.colorScheme.outlineVariant),
                modifier = Modifier.height(28.dp).width(32.dp)
            ) { 
                Text("\u2191", style = MaterialTheme.typography.labelSmall) 
            }
            Button(
                onClick = onMoveDown,
                enabled = canMoveDown,
                colors = ButtonDefaults.outlinedButtonColors(),
                border = BorderStroke(1.dp, if (canMoveDown) MaterialTheme.colorScheme.outline else MaterialTheme.colorScheme.outlineVariant),
                modifier = Modifier.height(28.dp).width(32.dp)
            ) { 
                Text("\u2193", style = MaterialTheme.typography.labelSmall) 
            }
        }
    }
}

private fun <T> MutableList<T>.swap(i: Int, j: Int) {
    val tmp = this[i]
    this[i] = this[j]
    this[j] = tmp
}
