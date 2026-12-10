package com.bingewise.mkt.local.util

import kotlin.io.encoding.Base64
import kotlin.io.encoding.ExperimentalEncodingApi

/** The localStorage JSON document driver keeps bytes inline as base64 blob keys. */
@OptIn(ExperimentalEncodingApi::class)
fun bytesToBase64(bytes: ByteArray): String = Base64.encode(bytes)

@OptIn(ExperimentalEncodingApi::class)
fun base64ToBytes(s: String): ByteArray = Base64.decode(s)