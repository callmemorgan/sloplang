#ifndef SLOP_WASM_SEARCH_H
#define SLOP_WASM_SEARCH_H

// Slop proves the finished instructions of a standalone module, so it can't
// call memchr or memcmp there. These loops stand in for the fast searches and
// give the same answers. Nothing trusts that. The checker finds each loop in
// the linked code and proves what it does.

// A search for a single byte leaves no loop to unroll. Clang warns about that.
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wpass-failed"

// Inline each one, so that a literal's bytes reach the loop that reads them.
#define SLOP_PLAIN __attribute__((always_inline)) static inline

// A checked module has no data section. Compare a literal byte by byte, so its
// bytes end up in the instructions.
#define SLOP_LITERAL(s) (__builtin_constant_p((s).len) && (s).len <= 128)

// The first offset at or after i where a test on the byte succeeds.
#define SLOP_SCAN(s, i, test) \
    require((i) <= (s).len, "search offset out of range"); \
    while ((i) < (s).len) { \
        uint8_t x = (s).data[i]; \
        if (test) break; \
        ++(i); \
    } \
    return (i)

SLOP_PLAIN size_t slop_wasm_find_byte(Bytes s, size_t i, uint8_t c) { SLOP_SCAN(s, i, x == c); }

SLOP_PLAIN bool slop_wasm_contains(Bytes s, uint8_t c) {
    if (!SLOP_LITERAL(s)) return slop_wasm_find_byte(s, 0, c) < s.len;
    #pragma clang loop unroll(full)
    for (size_t i = 0; i < s.len; ++i)
        if (s.data[i] == c) return true;
    return false;
}

#define SLOP_PIECE(type) do { \
        type x, y; \
        __builtin_memcpy(&x, a + i, sizeof x); \
        __builtin_memcpy(&y, b + i, sizeof y); \
        if (x != y) return false; \
        i += sizeof x; \
    } while (0)

SLOP_PLAIN bool slop_wasm_same(const uint8_t *a, const uint8_t *b, size_t n) {
    size_t i = 0;
    #pragma clang loop unroll(full)
    while (n - i >= 8) SLOP_PIECE(uint64_t);
    if (n & 4) SLOP_PIECE(uint32_t);
    if (n & 2) SLOP_PIECE(uint16_t);
    if (n & 1) SLOP_PIECE(uint8_t);
    return true;
}

SLOP_PLAIN bool slop_wasm_starts_with(Bytes s, size_t at, Bytes word) {
    if (at > s.len || word.len > s.len - at) return false;
    if (SLOP_LITERAL(word)) return slop_wasm_same(s.data + at, word.data, word.len);
    for (size_t i = 0; i < word.len; ++i)
        if (s.data[at + i] != word.data[i]) return false;
    return true;
}

SLOP_PLAIN bool slop_wasm_equal(Bytes a, Bytes b) {
    return a.len == b.len && slop_wasm_starts_with(a, 0, b);
}

SLOP_PLAIN size_t slop_wasm_find_bytes(Bytes s, size_t i, Bytes word) {
    require(i <= s.len, "search offset out of range");
    while (i < s.len && !slop_wasm_starts_with(s, i, word)) ++i;
    return i;
}

SLOP_PLAIN size_t slop_wasm_find_any(Bytes s, size_t i, Bytes set) { SLOP_SCAN(s, i, slop_wasm_contains(set, x)); }

SLOP_PLAIN size_t slop_wasm_skip_any(Bytes s, size_t i, Bytes set) { SLOP_SCAN(s, i, !slop_wasm_contains(set, x)); }

SLOP_PLAIN uint8_t slop_wasm_fold(uint8_t x) { return x >= 'A' && x <= 'Z' ? x + 32 : x; }

SLOP_PLAIN bool slop_wasm_ascii_eq(Bytes a, Bytes b) {
    if (a.len != b.len) return false;
    if (SLOP_LITERAL(b)) {
        #pragma clang loop unroll(full)
        for (size_t i = 0; i < b.len; ++i) {
            // Only a letter has another case.
            uint8_t x = a.data[i], y = slop_wasm_fold(b.data[i]);
            if (x != y && (y < 'a' || y > 'z' || x != y - 32)) return false;
        }
        return true;
    }
    for (size_t i = 0; i < b.len; ++i)
        if (slop_wasm_fold(a.data[i]) != slop_wasm_fold(b.data[i])) return false;
    return true;
}

SLOP_PLAIN size_t slop_wasm_find_non_ascii(Bytes s, size_t i) { SLOP_SCAN(s, i, x >= 128); }

SLOP_PLAIN bool slop_wasm_is_ascii(Bytes s) { return slop_wasm_find_non_ascii(s, 0) == s.len; }

#pragma clang diagnostic pop
#undef SLOP_PLAIN
#undef SLOP_LITERAL
#undef SLOP_PIECE
#undef SLOP_SCAN
#define equal slop_wasm_equal
#define sl_contains slop_wasm_contains
#define sl_starts_with slop_wasm_starts_with
#define sl_find_byte slop_wasm_find_byte
#define sl_find_bytes slop_wasm_find_bytes
#define sl_find_any slop_wasm_find_any
#define sl_skip_any slop_wasm_skip_any
#define sl_find_non_ascii slop_wasm_find_non_ascii
#define sl_is_ascii slop_wasm_is_ascii
#define sl_ascii_eq slop_wasm_ascii_eq

#endif
