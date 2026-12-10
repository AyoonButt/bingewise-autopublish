package com.bingewise.mkt.data

/**
 * Minimal SHA-1 — needed for Cloudinary signature params on wasm where
 * java.security/crypto libraries don't exist. Test vectors in Sha1Test.
 */
internal fun sha1Hex(message: String): String = sha1Hex(message.encodeToByteArray())

internal fun sha1Hex(bytes: ByteArray): String {
    val messageLen = bytes.size
    val paddedLen = (((messageLen + 8) / 64) + 1) * 64
    val padded = ByteArray(paddedLen)
    bytes.copyInto(padded)
    padded[messageLen] = 0x80.toByte()
    val bitLen = messageLen.toLong() * 8
    for (i in 0 until 8) {
        padded[paddedLen - 1 - i] = ((bitLen ushr (8 * i)) and 0xFF).toByte()
    }

    var h0 = 0x67452301
    var h1 = 0xEFCDAB89.toInt()
    var h2 = 0x98BADCFE.toInt()
    var h3 = 0x10325476
    var h4 = 0xC3D2E1F0.toInt()

    val w = IntArray(80)
    var off = 0
    while (off < paddedLen) {
        for (i in 0 until 16) {
            val j = off + i * 4
            w[i] = ((padded[j].toInt() and 0xFF) shl 24) or
                ((padded[j + 1].toInt() and 0xFF) shl 16) or
                ((padded[j + 2].toInt() and 0xFF) shl 8) or
                (padded[j + 3].toInt() and 0xFF)
        }
        for (i in 16 until 80) {
            w[i] = (w[i - 3] xor w[i - 8] xor w[i - 14] xor w[i - 16]).rotateLeft(1)
        }
        var a = h0
        var b = h1
        var c = h2
        var d = h3
        var e = h4
        for (i in 0 until 80) {
            val f: Int
            val k: Int
            when {
                i < 20 -> { f = (b and c) or (b.inv() and d); k = 0x5A827999 }
                i < 40 -> { f = b xor c xor d; k = 0x6ED9EBA1 }
                i < 60 -> { f = (b and c) or (b and d) or (c and d); k = 0x8F1BBCDC.toInt() }
                else -> { f = b xor c xor d; k = 0xCA62C1D6.toInt() }
            }
            val temp = a.rotateLeft(5) + f + e + k + w[i]
            e = d
            d = c
            c = b.rotateLeft(30)
            b = a
            a = temp
        }
        h0 += a
        h1 += b
        h2 += c
        h3 += d
        h4 += e
        off += 64
    }

    return buildString(40) {
        appendHex8(h0)
        appendHex8(h1)
        appendHex8(h2)
        appendHex8(h3)
        appendHex8(h4)
    }
}

private const val HEX = "0123456789abcdef"

private fun StringBuilder.appendHex8(v: Int) {
    for (i in 7 downTo 0) append(HEX[(v ushr (i * 4)) and 0xF])
}
