package com.bingewise.mkt.ui.log

import androidx.compose.runtime.mutableStateListOf
import com.bingewise.mkt.local.util.epochMillis

enum class StudioLogLevel { INFO, WARN, ERROR }

data class StudioLogEntry(
    val timestamp: String,
    val level: StudioLogLevel,
    val tag: String,
    val message: String,
) {
    fun format(): String = "$timestamp ${level.name} [$tag] $message"
}

/**
 * In-app log buffer (the Logs tab's data source for browser/Kotlin-side logs).
 *
 * Fed by the Ktor logger (Platform.wasmJs) and section error paths. Rust-side
 * entries are fetched separately via fetchRustLogs() and merged in the UI;
 * this buffer is session-only and capped so a verbose HTTP log can't grow
 * unbounded in the webview.
 */
object StudioLog {
    private const val MAX_ENTRIES = 1_000
    private const val MAX_MESSAGE_CHARS = 4_000

    private val _entries = mutableStateListOf<StudioLogEntry>()

    /** Live snapshot list — reading it in composition recomposes on change. */
    val entries: List<StudioLogEntry> get() = _entries

    fun log(level: StudioLogLevel, tag: String, message: String) {
        val clean = message.replace('\n', ' ').let {
            if (it.length > MAX_MESSAGE_CHARS) it.take(MAX_MESSAGE_CHARS) + "…" else it
        }
        _entries.add(StudioLogEntry(formatTimestamp(epochMillis()), level, tag, clean))
        while (_entries.size > MAX_ENTRIES) _entries.removeAt(0)
    }

    fun info(tag: String, message: String) = log(StudioLogLevel.INFO, tag, message)
    fun warn(tag: String, message: String) = log(StudioLogLevel.WARN, tag, message)
    fun error(tag: String, message: String) = log(StudioLogLevel.ERROR, tag, message)

    fun clear() = _entries.clear()

    fun exportText(): String = _entries.joinToString("\n") { it.format() }

    /** Parse one Rust log line: `<rfc3339>|<LEVEL>|<target>|<message>`. */
    fun parseRustLine(line: String): StudioLogEntry {
        val parts = line.split("|", limit = 4)
        if (parts.size < 4) return StudioLogEntry("", StudioLogLevel.INFO, "rust", line)
        val level = when {
            parts[1].contains("ERROR", ignoreCase = true) -> StudioLogLevel.ERROR
            parts[1].contains("WARN", ignoreCase = true) -> StudioLogLevel.WARN
            else -> StudioLogLevel.INFO
        }
        return StudioLogEntry(parts[0], level, parts[2], parts[3])
    }

    /** Epoch millis -> UTC `YYYY-MM-DDTHH:MM:SSZ` (civil-from-days; modern dates only). */
    fun formatTimestamp(epochMillis: Long): String {
        val secs = epochMillis / 1000
        val days = secs / 86_400
        val tod = secs % 86_400
        fun pad(v: Long, w: Int = 2) = v.toString().padStart(w, '0')
        val hh = tod / 3_600
        val mm = (tod % 3_600) / 60
        val ss = tod % 60
        val z = days + 719_468
        val era = z / 146_097
        val doe = z - era * 146_097
        val yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365
        var y = yoe + era * 400
        val doy = doe - (365 * yoe + yoe / 4 - yoe / 100)
        val mp = (5 * doy + 2) / 153
        val d = doy - (153 * mp + 2) / 5 + 1
        val m = if (mp < 10) mp + 3 else mp - 9
        if (m <= 2) y += 1
        return "${pad(y, 4)}-${pad(m)}-${pad(d)}T${pad(hh)}:${pad(mm)}:${pad(ss)}Z"
    }
}
