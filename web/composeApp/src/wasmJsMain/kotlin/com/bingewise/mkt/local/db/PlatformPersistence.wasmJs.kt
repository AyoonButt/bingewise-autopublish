package com.bingewise.mkt.local.db

import kotlin.js.ExperimentalWasmJsInterop
import kotlin.js.JsAny
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlin.coroutines.resume

private const val DB_NAME = "mkt.studio.db.v1"
private const val STORE_NAME = "snapshot"

@OptIn(ExperimentalWasmJsInterop::class)
private external interface IDBFactory : JsAny {
    fun open(name: String, version: Int): IDBOpenDBRequest
    fun deleteDatabase(name: String): IDBRequest
}

@OptIn(ExperimentalWasmJsInterop::class)
private external interface IDBOpenDBRequest : JsAny {
    var onupgradeneeded: (() -> Unit)?
    var onsuccess: (() -> Unit)?
    var onerror: (() -> Unit)?
    val result: JsAny?
}

@OptIn(ExperimentalWasmJsInterop::class)
private external interface IDBRequest : JsAny {
    var onsuccess: (() -> Unit)?
    var onerror: (() -> Unit)?
    val result: JsAny?
}

@OptIn(ExperimentalWasmJsInterop::class)
private external interface IDBDatabase : JsAny {
    fun transaction(storeNames: String, mode: String): IDBTransaction
    fun createObjectStore(name: String): IDBObjectStore
    fun close()
}

@OptIn(ExperimentalWasmJsInterop::class)
private external interface IDBTransaction : JsAny {
    fun objectStore(name: String): IDBObjectStore
}

@OptIn(ExperimentalWasmJsInterop::class)
private external interface IDBObjectStore : JsAny {
    fun get(key: JsAny): IDBRequest
    fun put(value: JsAny, key: JsAny): IDBRequest
}

@OptIn(ExperimentalWasmJsInterop::class)
private fun getIndexedDB(): IDBFactory { js("return indexedDB;") }

@OptIn(ExperimentalWasmJsInterop::class)
private fun toJsString(value: String): JsAny { js("return value;") }

@OptIn(ExperimentalWasmJsInterop::class)
private fun fromJsString(value: JsAny?): String? { js("return value ?? null;") }

actual fun platformPersistence(): Persistence = IndexedDbPersistence

@OptIn(ExperimentalWasmJsInterop::class)
internal object IndexedDbPersistence : Persistence {

    private var db: IDBDatabase? = null

    private suspend fun ensureDb(): IDBDatabase {
        db?.let { return it }
        val opened = suspendCancellableCoroutine { cont ->
            val factory = getIndexedDB()
            val req = factory.open(DB_NAME, 1)
            req.onupgradeneeded = {
                val database = req.result as IDBDatabase
                database.createObjectStore(STORE_NAME)
            }
            req.onsuccess = {
                cont.resume(req.result as IDBDatabase)
            }
            req.onerror = {
                cont.resume(req.result as IDBDatabase)
            }
        }
        db = opened
        return opened
    }

    override suspend fun read(): String? {
        val database = ensureDb()
        val tx = database.transaction(STORE_NAME, "readonly")
        val store = tx.objectStore(STORE_NAME)
        val req = store.get(toJsString(DB_NAME))
        suspendCancellableCoroutine<Unit> { cont ->
            req.onsuccess = { cont.resume(Unit) }
            req.onerror = { cont.resume(Unit) }
        }
        return fromJsString(req.result)?.takeIf { it.isNotBlank() }
    }

    override suspend fun write(blob: String) {
        val database = ensureDb()
        val tx = database.transaction(STORE_NAME, "readwrite")
        val store = tx.objectStore(STORE_NAME)
        val req = store.put(toJsString(blob), toJsString(DB_NAME))
        suspendCancellableCoroutine<Unit> { cont ->
            req.onsuccess = { cont.resume(Unit) }
            req.onerror = { cont.resume(Unit) }
        }
    }
}

/** Dev helper: delete the IndexedDB database. */
@OptIn(ExperimentalWasmJsInterop::class)
fun clearLocalStore() {
    getIndexedDB().deleteDatabase(DB_NAME)
}
