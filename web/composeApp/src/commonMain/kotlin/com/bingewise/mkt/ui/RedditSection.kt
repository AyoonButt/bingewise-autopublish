package com.bingewise.mkt.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.bingewise.mkt.data.platformHttpClient
import com.bingewise.mkt.ui.log.StudioLog
import io.ktor.client.call.body
import io.ktor.client.request.header
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.http.ContentType
import io.ktor.http.contentType
import kotlinx.coroutines.launch
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put

/**
 * Reddit list sourcing via the hosted engine server (POST /source/reddit).
 *
 * The browser cannot call Reddit/agent-reach directly (CORS + login/browser
 * session live on the host), so this talks to `engine/server.py`, which runs
 * the Python pipeline server-side and enqueues draft runs into the shared
 * queue. Engine server: `python3 -m engine --serve` on the autopublish host.
 */
@Composable
fun RedditSection() {
    val scope = rememberCoroutineScope()
    // Server-side agent-reach searches + TMDB resolution can take well over
    // the default 30s client timeout; allow up to 3 minutes.
    val client = remember { platformHttpClient(180_000) }

    var baseUrl by remember { mutableStateOf("http://127.0.0.1:8790") }
    var token by remember { mutableStateOf("") }
    var subreddit by remember { mutableStateOf("HorrorMovies") }
    var query by remember { mutableStateOf("top 10 underrated horror") }
    var anchored by remember { mutableStateOf(false) }

    var loading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var resultText by remember { mutableStateOf<String?>(null) }
    var warningsText by remember { mutableStateOf<String?>(null) }

    fun search() {
        loading = true
        error = null
        resultText = null
        warningsText = null
        scope.launch {
            runCatching {
                val body = buildJsonObject {
                    put("mode", if (anchored) "anchored" else "community")
                    put("subreddit", subreddit.trim().removePrefix("r/"))
                    put("query", query.trim())
                    put("limit", 12)
                }.toString()
                val url = baseUrl.trim().trimEnd('/') + "/source/reddit"
                val text = client.post(url) {
                    contentType(ContentType.Application.Json)
                    if (token.isNotBlank()) header("X-Engine-Token", token.trim())
                    setBody(body)
                }.body<String>()
                Json.parseToJsonElement(text).jsonObject
            }.onSuccess { obj ->
                val rangeError = obj["error"]?.jsonPrimitive?.contentOrNull
                if (rangeError != null) {
                    error = rangeError
                } else {
                    val fetched = obj["fetched_count"]?.jsonPrimitive?.contentOrNull ?: "?"
                    val gate = obj["passed_gate_count"]?.jsonPrimitive?.contentOrNull ?: "?"
                    val resolved = obj["resolved_count"]?.jsonPrimitive?.contentOrNull ?: "?"
                    val pending = obj["pending_count"]?.jsonPrimitive?.contentOrNull ?: "?"
                    val queued = obj["queued_runs"]?.jsonArray?.size ?: 0
                    resultText = "Fetched $fetched · gate $gate · resolved $resolved · pending $pending\n" +
                        "Enqueued $queued draft run(s) — approve/schedule them from the queue (engine server)."
                    val warnings = obj["warnings"]?.jsonArray
                        ?.mapNotNull { it.jsonPrimitive.contentOrNull }
                        .orEmpty()
                    if (warnings.isNotEmpty()) warningsText = warnings.joinToString("\n")
                }
                loading = false
            }.onFailure {
                StudioLog.error("reddit", it.message ?: "search failed")
                error = (it.message ?: "request failed") +
                    " — is the engine server running at $baseUrl? (python3 -m engine --serve)"
                loading = false
            }
        }
    }

    Card(Modifier.fillMaxWidth().padding(12.dp)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Reddit Lists (engine server)", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text(
                "Searches run server-side via agent-reach on the engine host and land as draft runs in the shared queue.",
                style = MaterialTheme.typography.bodySmall
            )

            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    baseUrl, { baseUrl = it },
                    label = { Text("Engine server URL") },
                    singleLine = true,
                    modifier = Modifier.weight(1f)
                )
                OutlinedTextField(
                    token, { token = it },
                    label = { Text("Engine token (optional)") },
                    singleLine = true,
                    modifier = Modifier.weight(1f)
                )
            }

            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    subreddit, { subreddit = it },
                    label = { Text("Subreddit (no r/)") },
                    singleLine = true,
                    modifier = Modifier.weight(1f)
                )
                OutlinedTextField(
                    query, { query = it },
                    label = { Text("Search query") },
                    singleLine = true,
                    modifier = Modifier.weight(1f)
                )
            }

            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (anchored) {
                    OutlinedButton(onClick = { anchored = false }) { Text("List posts") }
                    Button(onClick = { anchored = true }) { Text("Anchored answers") }
                } else {
                    Button(onClick = { anchored = false }) { Text("List posts") }
                    OutlinedButton(onClick = { anchored = true }) { Text("Anchored answers") }
                }
            }

            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = { search() },
                    enabled = !loading && (query.isNotBlank() || subreddit.isNotBlank())
                ) { Text("Search Reddit lists") }
                if (loading) {
                    CircularProgressIndicator(Modifier.width(18.dp))
                    Text("Searching via engine server (can take a minute or two)…", style = MaterialTheme.typography.bodySmall)
                }
            }

            error?.let {
                Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            }
            resultText?.let {
                Text(it, style = MaterialTheme.typography.bodySmall)
            }
            warningsText?.let {
                Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            }
        }
    }
}
