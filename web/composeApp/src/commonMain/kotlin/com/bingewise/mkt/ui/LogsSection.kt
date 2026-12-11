package com.bingewise.mkt.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.bingewise.mkt.data.clearRustLogs
import com.bingewise.mkt.data.downloadFileToBrowser
import com.bingewise.mkt.data.fetchRustLogs
import com.bingewise.mkt.ui.log.StudioLog
import com.bingewise.mkt.ui.log.StudioLogEntry
import com.bingewise.mkt.ui.log.StudioLogLevel
import kotlinx.coroutines.launch

/**
 * Logs destination: in-app log buffer (Ktor HTTP + section errors) merged with
 * the Rust engine's file log when running in the Tauri desktop shell.
 * In a plain browser only the in-app buffer exists (session-only).
 */
@Composable
fun LogsSection() {
    val scope = rememberCoroutineScope()

    var levelFilter by remember { mutableStateOf<StudioLogLevel?>(null) }
    var textFilter by remember { mutableStateOf("") }
    var rustEntries by remember { mutableStateOf<List<StudioLogEntry>>(emptyList()) }
    var rustAvailable by remember { mutableStateOf<Boolean?>(null) } // null = not checked yet

    fun refreshRust() {
        scope.launch {
            val text = fetchRustLogs(300)
            if (text == null) {
                rustAvailable = false
            } else {
                rustAvailable = true
                rustEntries = text.lineSequence()
                    .map { it.trimEnd() }
                    .filter { it.isNotBlank() }
                    .map { StudioLog.parseRustLine(it) }
                    .toList()
            }
        }
    }

    LaunchedEffect(Unit) {
        StudioLog.info("logs", "Logs tab opened")
        refreshRust()
    }

    fun matches(entry: StudioLogEntry): Boolean {
        if (levelFilter != null && entry.level != levelFilter) return false
        val q = textFilter.trim()
        return q.isEmpty() || entry.tag.contains(q, ignoreCase = true) ||
            entry.message.contains(q, ignoreCase = true)
    }

    val inApp = StudioLog.entries.filter { matches(it) }
    val rust = rustEntries.filter { matches(it) }

    fun exportAll() {
        val text = buildString {
            appendLine("# Marketing Studio logs")
            appendLine()
            appendLine("# In-app log (browser session)")
            appendLine(StudioLog.exportText())
            appendLine()
            appendLine("# Rust engine log")
            rustEntries.forEach { appendLine(it.format()) }
        }
        downloadFileToBrowser("marketing-studio-logs.txt", text.toUtf8Bytes(), "text/plain")
        StudioLog.info("logs", "logs exported (${inApp.size} in-app, ${rustEntries.size} rust entries)")
    }

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        StudioSectionCard(
            title = "Logs",
            subtitle = "In-app entries (HTTP + errors this session) and, in the desktop shell, the Rust engine log file (proxy/save errors persist on disk).",
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                OutlinedTextField(
                    textFilter, { textFilter = it },
                    label = { Text("Filter text (tag or message)") },
                    singleLine = true,
                    modifier = Modifier.weight(1f),
                )
            }
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                listOf(null to "All", StudioLogLevel.INFO to "Info", StudioLogLevel.WARN to "Warn", StudioLogLevel.ERROR to "Error")
                    .forEach { (level, label) ->
                        if (levelFilter == level) {
                            Button(onClick = { levelFilter = level }) { Text(label) }
                        } else {
                            OutlinedButton(onClick = { levelFilter = level }) { Text(label) }
                        }
                    }
            }
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Button(onClick = { refreshRust() }) { Text("Refresh Rust log") }
                OutlinedButton(
                    onClick = {
                        scope.launch {
                            val clearedRust = clearRustLogs()
                            if (clearedRust) rustEntries = emptyList()
                            StudioLog.clear()
                            StudioLog.info("logs", "logs cleared (rust cleared: $clearedRust)")
                        }
                    }
                ) { Text("Clear logs") }
                OutlinedButton(onClick = { exportAll() }) { Text("Export .txt") }
            }

            Text(
                when (rustAvailable) {
                    null -> "Rust log: checking…"
                    true -> "Rust log: ${rustEntries.size} entries loaded from the desktop shell log file."
                    false -> "Rust log: unavailable — not running in the desktop (Tauri) shell. Showing the in-app log only."
                },
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }

        StudioSectionCard(title = "Rust engine log") {
            if (rustAvailable == false) {
                Text(
                    "No Rust log in browser mode. Launch the Tauri desktop shell to capture proxy/save-download errors on disk.",
                    style = MaterialTheme.typography.bodySmall,
                )
            } else if (rust.isEmpty()) {
                Text("No Rust entries match the current filter.", style = MaterialTheme.typography.bodySmall)
            } else {
                LazyColumn(Modifier.fillMaxWidth().height(240.dp).padding(top = 4.dp)) {
                    items(rust) { entry -> LogLine(entry) }
                }
            }
        }

        StudioSectionCard(title = "In-app log (${inApp.size} shown)") {
            if (inApp.isEmpty()) {
                Text("No in-app entries yet — HTTP activity and errors from this session will appear here.", style = MaterialTheme.typography.bodySmall)
            } else {
                LazyColumn(Modifier.fillMaxWidth().height(320.dp).padding(top = 4.dp)) {
                    items(inApp) { entry -> LogLine(entry) }
                }
            }
        }
    }
}

/** Minimal UTF-8 encoder (commonMain has no String.encodeToByteArray on Wasm). */
private fun String.toUtf8Bytes(): ByteArray {
    val out = mutableListOf<Byte>()
    var i = 0
    while (i < length) {
        var cp = this[i].code
        if (cp in 0xD800..0xDBFF && i + 1 < length) {
            val lo = this[i + 1].code
            if (lo in 0xDC00..0xDFFF) {
                cp = 0x10000 + ((cp - 0xD800) shl 10) + (lo - 0xDC00)
                i++
            }
        }
        when {
            cp < 0x80 -> out.add(cp.toByte())
            cp < 0x800 -> {
                out.add((0xC0 or (cp shr 6)).toByte())
                out.add((0x80 or (cp and 0x3F)).toByte())
            }
            cp < 0x10000 -> {
                out.add((0xE0 or (cp shr 12)).toByte())
                out.add((0x80 or ((cp shr 6) and 0x3F)).toByte())
                out.add((0x80 or (cp and 0x3F)).toByte())
            }
            else -> {
                out.add((0xF0 or (cp shr 18)).toByte())
                out.add((0x80 or ((cp shr 12) and 0x3F)).toByte())
                out.add((0x80 or ((cp shr 6) and 0x3F)).toByte())
                out.add((0x80 or (cp and 0x3F)).toByte())
            }
        }
        i++
    }
    return out.toByteArray()
}

@Composable
private fun LogLine(entry: StudioLogEntry) {
    val color = when (entry.level) {
        StudioLogLevel.ERROR -> MaterialTheme.colorScheme.error
        StudioLogLevel.WARN -> MaterialTheme.colorScheme.tertiary
        StudioLogLevel.INFO -> MaterialTheme.colorScheme.onSurface
    }
    Text(
        entry.format(),
        style = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace),
        color = color,
        fontWeight = if (entry.level == StudioLogLevel.ERROR) FontWeight.SemiBold else FontWeight.Normal,
        modifier = Modifier.padding(vertical = 2.dp),
    )
}
