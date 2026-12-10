package com.bingewise.mkt.data

import kotlin.test.Test
import kotlin.test.assertEquals

class Sha1Test {
    @Test
    fun knownVectors() {
        assertEquals("da39a3ee5e6b4b0d3255bfef95601890afd80709", sha1Hex(""))
        assertEquals("a9993e364706816aba3e25717850c26c9cd0d89d", sha1Hex("abc"))
        assertEquals(
            "2fd4e1c67a2d28fced849ee1bb76e7391b93eb12",
            sha1Hex("The quick brown fox jumps over the lazy dog")
        )
    }

    @Test
    fun messagesSpanningMultipleBlocks() {
        assertEquals("7f9000257a4918d7072655ea468540cdcbd42e0c", sha1Hex("a".repeat(100)))
        assertEquals("c3efa690fa3fdd2e2526853eed670538ea127638", sha1Hex("x".repeat(1000)))
    }
}
