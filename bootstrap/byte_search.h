#ifndef SLOP_BYTE_SEARCH_H
#define SLOP_BYTE_SEARCH_H

// Operations on bounded byte slices. Every search accepts the end offset.
// Byte searches return the original slice length when a match is absent.
#include <limits.h>
#ifndef _WIN32
#include <fnmatch.h>
#include <regex.h>
#endif
#if !defined(__wasi__) && !defined(SLOP_WASM_TARGET)
#include <pthread.h>
#endif
#if defined(__AVX2__)
#include <immintrin.h>

// Input slices can start at any byte, with no extra alignment guarantee.
static inline __m256i slop_load32(const uint8_t *p) {
    __m256i bytes;
    memcpy(&bytes, p, sizeof bytes);
    return bytes;
}
#endif
#include "rvv.h"

static inline size_t slop_search_end(Bytes s, size_t from) {
    require(from == s.len, "search offset out of range");
    return s.len;
}

#ifdef SLOP_RVV
// Ask for a length on every pass. The processor never grants more than the
// bytes left, so each loop also handles the tail, whatever the register size.
SLOP_RVV size_t slop_rvv_find_byte(Bytes s, size_t from, uint8_t c) {
    for (size_t n; from < s.len; from += n) {
        n = __riscv_vsetvl_e8m4(s.len - from);
        vuint8m4_t x = __riscv_vle8_v_u8m4(s.data + from, n);
        long hit = __riscv_vfirst_m_b2(__riscv_vmseq_vx_u8m4_b2(x, c, n), n);
        if (hit >= 0) return from + (size_t)hit;
    }
    return s.len;
}
#endif

static inline size_t sl_find_byte(Bytes s, size_t from, uint8_t c) {
    if (from >= s.len) return slop_search_end(s, from);
#ifdef SLOP_RVV
    if (slop_has_rvv()) return slop_rvv_find_byte(s, from, c);
#endif
    const uint8_t *found = memchr(s.data + from, c, s.len - from);
    return found ? (size_t)(found - s.data) : s.len;
}

static inline size_t slop_find_long(Bytes s, size_t from, Bytes x, bool fold);

#ifdef SLOP_RVV
SLOP_RVV size_t slop_rvv_find_bytes(Bytes s, size_t from, Bytes needle) {
    size_t n = needle.len, limit = s.len - n + 1;
    // Check both ends of each candidate position. There are at most
    // limit - from of them, so the second load ends at most at s.len.
    for (size_t vl; from < limit; from += vl) {
        const uint8_t *p = s.data + from;
        vl = __riscv_vsetvl_e8m4(limit - from);
        vbool2_t left = __riscv_vmseq_vx_u8m4_b2(__riscv_vle8_v_u8m4(p, vl), needle.data[0], vl);
        vbool2_t right = __riscv_vmseq_vx_u8m4_b2(__riscv_vle8_v_u8m4(p + n - 1, vl), needle.data[n - 1], vl);
        vbool2_t hits = __riscv_vmand_mm_b2(left, right, vl);
        for (long i; (i = __riscv_vfirst_m_b2(hits, vl)) >= 0;) {
            if (n == 2 || !memcmp(p + i + 1, needle.data + 1, n - 2)) return from + (size_t)i;
            hits = __riscv_vmandn_mm_b2(hits, __riscv_vmsif_m_b2(hits, vl), vl);
        }
    }
    return s.len;
}
#endif

static inline size_t sl_find_bytes(Bytes s, size_t from, Bytes needle) {
    if (from >= s.len) return slop_search_end(s, from);
    size_t n = needle.len;
    if (!n) return from;
    if (n > s.len - from) return s.len;
    if (n == 1) return sl_find_byte(s, from, needle.data[0]);
    size_t limit = s.len - n + 1;
#if defined(__AVX2__)
    // Check both ends of 32 candidate positions in parallel. The second
    // load ends at most at s.len, even on the final overlapping block.
    // Bound the cost of a false positive on repetitive data.
    if (n <= 16 && limit - from >= 32) {
        __m256i a = _mm256_set1_epi8((char)needle.data[0]);
        __m256i b = _mm256_set1_epi8((char)needle.data[n - 1]);
        for (;;) {
            const uint8_t *p = s.data + from;
            __m256i left = slop_load32(p);
            __m256i right = slop_load32(p + n - 1);
            __m256i hits = _mm256_and_si256(_mm256_cmpeq_epi8(left, a),
                                            _mm256_cmpeq_epi8(right, b));
            unsigned mask = (unsigned)_mm256_movemask_epi8(hits);
            while (mask) {
                unsigned i = (unsigned)__builtin_ctz(mask);
                if (n == 2 || !memcmp(p + i + 1, needle.data + 1, n - 2)) return from + i;
                mask &= mask - 1;
            }
            if (from == limit - 32) return s.len;
            from = limit - from < 64 ? limit - 32 : from + 32;
        }
    }
#elif defined(SLOP_RVV)
    if (n <= 16 && slop_has_rvv()) return slop_rvv_find_bytes(s, from, needle);
#endif
#if defined(__linux__) && defined(_GNU_SOURCE)
    if (n > 16) {
        const uint8_t *found = memmem(s.data + from, s.len - from, needle.data, n);
        return found ? (size_t)(found - s.data) : s.len;
    }
#endif
    // Without memmem, a repetitive long needle can make candidate checks
    // cost n bytes per position. Count the bytes they compare, and switch
    // to the linear two-way search once that work exceeds twice the
    // distance scanned. Ordinary text keeps the fast memchr loop.
    size_t start = from, work = 0;
    while (from < limit) {
        const uint8_t *p = memchr(s.data + from, needle.data[0], limit - from);
        if (!p) break;
        from = (size_t)(p - s.data);
        if (n <= 16) {
            if (!memcmp(p + 1, needle.data + 1, n - 1)) return from;
        } else {
            size_t i = 1;
            while (i < n && p[i] == needle.data[i]) ++i;
#ifdef SLOP_SEARCH_TRACE
            SLOP_SEARCH_TRACE(i == n ? n - 1 : i);
#endif
            if (i == n) return from;
            if (from + 1 == limit) return s.len;
            if (i > SIZE_MAX - work) return slop_find_long(s, from + 1, needle, false);
            work += i;
            if (work > 4096 && (work - 4096) / 2 > from - start)
                return slop_find_long(s, from + 1, needle, false);
        }
        ++from;
    }
    return s.len;
}

#ifdef SLOP_RVV
SLOP_RVV size_t slop_rvv_seek_set(Bytes s, size_t from, Bytes set, bool skip) {
    for (size_t n; from < s.len; from += n) {
        n = __riscv_vsetvl_e8m4(s.len - from);
        vuint8m4_t x = __riscv_vle8_v_u8m4(s.data + from, n);
        vbool2_t hits = __riscv_vmseq_vx_u8m4_b2(x, set.data[0], n);
        if (set.len > 1) hits = __riscv_vmor_mm_b2(hits, __riscv_vmseq_vx_u8m4_b2(x, set.data[1], n), n);
        if (set.len > 2) hits = __riscv_vmor_mm_b2(hits, __riscv_vmseq_vx_u8m4_b2(x, set.data[2], n), n);
        if (set.len > 3) hits = __riscv_vmor_mm_b2(hits, __riscv_vmseq_vx_u8m4_b2(x, set.data[3], n), n);
        if (skip) hits = __riscv_vmnot_m_b2(hits, n);
        long hit = __riscv_vfirst_m_b2(hits, n);
        if (hit >= 0) return from + (size_t)hit;
    }
    return s.len;
}
#endif

static inline size_t slop_seek_set(Bytes s, size_t from, Bytes set, bool skip) {
    if (from >= s.len) return slop_search_end(s, from);
    if (!set.len) return skip ? from : s.len;
    if (!skip && set.len == 1) return sl_find_byte(s, from, set.data[0]);
    if (set.len <= 4) {
        uint8_t a = set.data[0], b = set.len > 1 ? set.data[1] : a;
        uint8_t c = set.len > 2 ? set.data[2] : a, d = set.len > 3 ? set.data[3] : a;
#if defined(__AVX2__)
        while (s.len - from >= 32) {
            __m256i x = slop_load32(s.data + from);
            __m256i hits = _mm256_cmpeq_epi8(x, _mm256_set1_epi8((char)a));
            hits = _mm256_or_si256(hits, _mm256_cmpeq_epi8(x, _mm256_set1_epi8((char)b)));
            if (set.len > 2) {
                hits = _mm256_or_si256(hits, _mm256_cmpeq_epi8(x, _mm256_set1_epi8((char)c)));
                hits = _mm256_or_si256(hits, _mm256_cmpeq_epi8(x, _mm256_set1_epi8((char)d)));
            }
            unsigned mask = (unsigned)_mm256_movemask_epi8(hits);
            if (skip) mask = ~mask;
            if (mask) return from + (unsigned)__builtin_ctz(mask);
            from += 32;
        }
#elif defined(SLOP_RVV)
#ifdef SLOP_RVV_DISPATCH
        // Most skips cover a space or two, which takes less time than a call.
        for (size_t near = s.len - from < 4 ? s.len : from + 4; skip && from < near; ++from) {
            uint8_t x = s.data[from];
            if (!((x == a) | (x == b) | (x == c) | (x == d))) return from;
        }
#endif
        if (slop_has_rvv()) return slop_rvv_seek_set(s, from, set, skip);
#endif
        for (; from < s.len; ++from) {
            uint8_t x = s.data[from];
            if (((x == a) | (x == b) | (x == c) | (x == d)) != skip) break;
        }
    } else {
        uint64_t bits[4] = {0};
        for (size_t i = 0; i < set.len; ++i) {
            uint8_t x = set.data[i];
            bits[x / 64] |= UINT64_C(1) << (x % 64);
        }
        for (; from < s.len; ++from) {
            uint8_t x = s.data[from];
            if (((bits[x / 64] >> (x % 64)) & 1) != skip) break;
        }
    }
    return from;
}

static inline size_t sl_find_any(Bytes s, size_t from, Bytes set) {
    return slop_seek_set(s, from, set, false);
}

static inline size_t sl_skip_any(Bytes s, size_t from, Bytes set) {
    return slop_seek_set(s, from, set, true);
}

#ifdef SLOP_RVV
SLOP_RVV size_t slop_rvv_skip_range(Bytes s, size_t i, uint8_t low, uint8_t high) {
    // The same subtraction puts every miss above high-low.
    for (size_t n; i < s.len; i += n) {
        n = __riscv_vsetvl_e8m4(s.len - i);
        vuint8m4_t x = __riscv_vsub_vx_u8m4(__riscv_vle8_v_u8m4(s.data + i, n), low, n);
        long miss = __riscv_vfirst_m_b2(__riscv_vmsgtu_vx_u8m4_b2(x, (uint8_t)(high - low), n), n);
        if (miss >= 0) return i + (size_t)miss;
    }
    return s.len;
}
#endif

// Return the first position outside the inclusive byte interval. As in
// skip_any, an empty set consumes no bytes and an empty suffix is valid.
static inline size_t sl_skip_range(Bytes s, size_t i, uint8_t low, uint8_t high) {
    if (i >= s.len) return slop_search_end(s, i);
    if (high < low) return i;
#if defined(__AVX2__)
    // In modulo-256 arithmetic x-low exceeds high-low on both sides
    // of the interval. Saturating subtraction leaves only misses nonzero.
    if (s.len - i >= 32) {
        __m256i a = _mm256_set1_epi8((char)low);
        __m256i width = _mm256_set1_epi8((char)(high - low));
        while (s.len - i >= 32) {
            __m256i x = _mm256_sub_epi8(slop_load32(s.data + i), a);
            __m256i rest = _mm256_subs_epu8(x, width);
            unsigned mask = ~(unsigned)_mm256_movemask_epi8(
                _mm256_cmpeq_epi8(rest, _mm256_setzero_si256()));
            if (mask) return i + (unsigned)__builtin_ctz(mask);
            i += 32;
        }
    }
#elif defined(SLOP_RVV)
    if (slop_has_rvv()) return slop_rvv_skip_range(s, i, low, high);
#endif
    while (i < s.len && (uint8_t)(s.data[i] - low) <= high - low) ++i;
    return i;
}

#ifdef SLOP_RVV
SLOP_RVV size_t slop_rvv_find_control(Bytes s, size_t from, uint8_t a, uint8_t b) {
    for (size_t n; from < s.len; from += n) {
        n = __riscv_vsetvl_e8m4(s.len - from);
        vuint8m4_t x = __riscv_vle8_v_u8m4(s.data + from, n);
        vbool2_t hits = __riscv_vmsltu_vx_u8m4_b2(x, 32, n);
        hits = __riscv_vmor_mm_b2(hits, __riscv_vmseq_vx_u8m4_b2(x, a, n), n);
        hits = __riscv_vmor_mm_b2(hits, __riscv_vmseq_vx_u8m4_b2(x, b, n), n);
        long hit = __riscv_vfirst_m_b2(hits, n);
        if (hit >= 0) return from + (size_t)hit;
    }
    return s.len;
}
#endif

// Stop on a control byte (0..31) or either supplied delimiter. High-bit
// bytes are data, even on targets with signed char.
static inline size_t sl_find_control(Bytes s, size_t from, uint8_t a, uint8_t b) {
    if (from >= s.len) return slop_search_end(s, from);
#if defined(__AVX2__)
    while (s.len - from >= 32) {
        __m256i x = slop_load32(s.data + from);
        __m256i high = _mm256_and_si256(x, _mm256_set1_epi8((char)0xe0));
        __m256i hits = _mm256_cmpeq_epi8(high, _mm256_setzero_si256());
        hits = _mm256_or_si256(hits, _mm256_cmpeq_epi8(x, _mm256_set1_epi8((char)a)));
        hits = _mm256_or_si256(hits, _mm256_cmpeq_epi8(x, _mm256_set1_epi8((char)b)));
        unsigned mask = (unsigned)_mm256_movemask_epi8(hits);
        if (mask) return from + (unsigned)__builtin_ctz(mask);
        from += 32;
    }
#elif defined(SLOP_RVV)
    if (slop_has_rvv()) return slop_rvv_find_control(s, from, a, b);
#endif
    for (; from < s.len; ++from) {
        uint8_t x = s.data[from];
        if (x < 32 || x == a || x == b) break;
    }
    return from;
}

static inline uint8_t slop_fold_ascii(uint8_t x) {
    return x >= 'A' && x <= 'Z' ? (uint8_t)(x + ('a' - 'A')) : x;
}

#ifdef SLOP_RVV
SLOP_RVV size_t slop_rvv_find_non_ascii(Bytes s, size_t i) {
    for (size_t n; i < s.len; i += n) {
        n = __riscv_vsetvl_e8m4(s.len - i);
        vuint8m4_t x = __riscv_vle8_v_u8m4(s.data + i, n);
        long hit = __riscv_vfirst_m_b2(__riscv_vmsgtu_vx_u8m4_b2(x, 127, n), n);
        if (hit >= 0) return i + (size_t)hit;
    }
    return s.len;
}
#endif

// Return the absolute offset of the first byte >= 128. Callers can send
// only the affected records through a Unicode matcher. This is a byte
// search, so invalid UTF-8 and embedded zeros have no special meaning.
static inline size_t sl_find_non_ascii(Bytes s, size_t i) {
    if (i >= s.len) return slop_search_end(s, i);
#if defined(__AVX2__)
    while (s.len - i >= 128) {
        const uint8_t *p = s.data + i;
        __m256i a = _mm256_or_si256(slop_load32(p), slop_load32(p + 32));
        __m256i b = _mm256_or_si256(slop_load32(p + 64), slop_load32(p + 96));
        if (_mm256_movemask_epi8(_mm256_or_si256(a, b))) break;
        i += 128;
    }
    while (s.len - i >= 32) {
        unsigned mask = (unsigned)_mm256_movemask_epi8(slop_load32(s.data + i));
        if (mask) return i + (unsigned)__builtin_ctz(mask);
        i += 32;
    }
#elif defined(SLOP_RVV)
    if (slop_has_rvv()) return slop_rvv_find_non_ascii(s, i);
#endif
    while (s.len - i >= 8) {
        uint64_t word;
        memcpy(&word, s.data + i, sizeof word);
        if (word & UINT64_C(0x8080808080808080)) break;
        i += 8;
    }
    while (i < s.len && !(s.data[i] & 0x80u)) ++i;
    return i;
}

// The portable routines are ordinary Slop, compiled into a header. Keep
// their low-level input and diagnostic services private to the runtime.
#include "collections.h"
#include "byte_vec.h"

static inline uint8_t sl_narrow(size_t n) {
    require(n <= UINT8_MAX, "byte conversion overflow");
    return (uint8_t)n;
}

static inline size_t sl_usize_max(void) { return SIZE_MAX; }

// Report the exact message, including bytes past the first 255 and any
// embedded NUL. One fwrite keeps the line whole when several workers fail.
// Without memory for the line, fall back to a bounded C-string copy.
#if defined(__GNUC__) || defined(__clang__)
__attribute__((cold, noinline))
#endif
static _Noreturn void slop_fail_bytes(Bytes message) {
#if defined(SLOP_WASM_STANDALONE) || defined(SLOP_VERIFIED_LIBRARY) || defined(SLOP_VERIFIED_COMMAND)
    (void)message;
    slop_fail_check("assertion failed");
#else
    slop_parent_only();
    size_t head = strlen(slop_failure_prefix);
    size_t n = message.len <= SIZE_MAX - head - 1 ? head + message.len + 1 : 0;
    uint8_t *line = n ? malloc(n) : NULL;
    if (line) {
        memcpy(line, slop_failure_prefix, head);
        if (message.len) memcpy(line + head, message.data, message.len);
        line[n - 1] = '\n';
        // The no-memory fallback below goes through slop_fail_check.
        // Wait exactly once, after we know which diagnostic we can use.
        if (slop_chunk_failure) slop_chunk_failure(false);
        (void)fwrite(line, 1, n, stderr);
        free(line);
        (void)fflush(stderr);
        slop_stop();
    }
    char text[256];
    n = message.len < sizeof text ? message.len : sizeof text - 1;
    if (n) memcpy(text, message.data, n);
    text[n] = 0;
    slop_fail_check(text);
#endif
}

static inline void slop_require_bytes(bool condition, Bytes message) {
    if (!condition) slop_fail_bytes(message);
}

#include "core.h"

// For long patterns, use the two-way substring algorithm. Factor in both
// alphabet orders to find a critical cut and the period of its right half.
// Keep the cut one past the suffix predecessor to avoid negative indices.
// Callers pass a constant fold, so each mode compiles to its own loop.
static inline uint8_t slop_search_key(uint8_t x, bool fold) {
    return fold ? slop_fold_ascii(x) : x;
}

static inline size_t slop_fold_cut(Bytes x, bool fold, bool reverse, size_t *period) {
    size_t cut = 0, j = 0, k = 1, p = 1;
    while (k < x.len - j) {
        uint8_t a = slop_search_key(x.data[j + k], fold);
        uint8_t b = slop_search_key(x.data[cut + k - 1], fold);
        if (a == b) {
            if (k == p) { j += p; k = 1; }
            else ++k;
        } else if ((a < b) != reverse) {
            j += k;
            k = 1;
            p = j + 1 - cut;
        } else {
            cut = ++j;
            k = p = 1;
        }
    }
    *period = p;
    return cut;
}

// The caller guarantees 0 < x.len <= s.len - from.
static inline size_t slop_find_long(Bytes s, size_t from, Bytes x, bool fold) {
    size_t p, q;
    size_t cut = slop_fold_cut(x, fold, false, &p);
    size_t other = slop_fold_cut(x, fold, true, &q);
    if (other > cut) { cut = other; p = q; }
    size_t saved = 0, keep = 0;
    bool periodic = p <= x.len - cut &&
        (fold ? sl_ascii_eq((Bytes){x.data, cut}, (Bytes){x.data + p, cut})
              : !cut || !memcmp(x.data, x.data + p, cut));
    if (periodic)
        keep = x.len - p;
    else
        p = cut > x.len - cut ? cut : x.len - cut;
    // Compare the right half first. On a periodic shift, reuse only the
    // overlap that has already been checked. No scratch allocation.
    while (from <= s.len - x.len) {
        size_t i = cut > saved ? cut : saved;
        while (i < x.len &&
               slop_search_key(x.data[i], fold) == slop_search_key(s.data[from + i], fold))
            ++i;
        if (i < x.len) {
            from += i - cut + 1;
            saved = 0;
            continue;
        }
        i = cut;
        while (i > saved &&
               slop_search_key(x.data[i-1], fold) == slop_search_key(s.data[from+i-1], fold))
            --i;
        if (i <= saved) return from;
        from += p;
        saved = keep;
    }
    return s.len;
}

#ifdef SLOP_RVV
SLOP_RVV size_t slop_rvv_find_ascii_fold(Bytes s, size_t from, size_t limit, uint8_t a, uint8_t b, Bytes middle) {
    // A case bit may be ignored only when the target byte is a letter.
    uint8_t ma = a >= 'a' && a <= 'z' ? 32 : 0, mb = b >= 'a' && b <= 'z' ? 32 : 0;
    for (size_t vl; from < limit; from += vl) {
        const uint8_t *p = s.data + from;
        vl = __riscv_vsetvl_e8m4(limit - from);
        vuint8m4_t left = __riscv_vor_vx_u8m4(__riscv_vle8_v_u8m4(p, vl), ma, vl);
        vuint8m4_t right = __riscv_vor_vx_u8m4(__riscv_vle8_v_u8m4(p + middle.len + 1, vl), mb, vl);
        vbool2_t hits = __riscv_vmand_mm_b2(__riscv_vmseq_vx_u8m4_b2(left, a, vl), __riscv_vmseq_vx_u8m4_b2(right, b, vl), vl);
        for (long i; (i = __riscv_vfirst_m_b2(hits, vl)) >= 0;) {
            if (sl_ascii_eq((Bytes){p + i + 1, middle.len}, middle)) return from + (size_t)i;
            hits = __riscv_vmandn_mm_b2(hits, __riscv_vmsif_m_b2(hits, vl), vl);
        }
    }
    return s.len;
}
#endif

// Fold only ASCII letters. Embedded NULs and all high bytes compare exactly.
static inline size_t sl_find_ascii_fold(Bytes s, size_t from, Bytes needle) {
    if (from >= s.len) return slop_search_end(s, from);
    size_t n = needle.len;
    if (!n) return from;
    if (n > s.len - from) return s.len;
    if (n > 32) return slop_find_long(s, from, needle, true);
    uint8_t a = slop_fold_ascii(needle.data[0]);
    if (n == 1) {
        if (a < 'a' || a > 'z') return sl_find_byte(s, from, a);
        uint8_t pair[] = {a, (uint8_t)(a - 32)};
        return sl_find_any(s, from, (Bytes){pair, 2});
    }
    uint8_t b = slop_fold_ascii(needle.data[n - 1]);
    size_t limit = s.len - n + 1;
    Bytes middle = {needle.data + 1, n - 2};
#if defined(__AVX2__)
    if (limit - from >= 32) {
        // A case bit may be ignored only when the target byte is a letter.
        __m256i ma = _mm256_set1_epi8(a >= 'a' && a <= 'z' ? 32 : 0);
        __m256i mb = _mm256_set1_epi8(b >= 'a' && b <= 'z' ? 32 : 0);
        __m256i first = _mm256_set1_epi8((char)a), last = _mm256_set1_epi8((char)b);
        for (;;) {
            const uint8_t *p = s.data + from;
            __m256i left = _mm256_or_si256(ma, slop_load32(p));
            __m256i right = _mm256_or_si256(mb, slop_load32(p + n - 1));
            __m256i hits = _mm256_and_si256(_mm256_cmpeq_epi8(left, first),
                                            _mm256_cmpeq_epi8(right, last));
            unsigned mask = (unsigned)_mm256_movemask_epi8(hits);
            while (mask) {
                unsigned i = (unsigned)__builtin_ctz(mask);
                if (sl_ascii_eq((Bytes){p + i + 1, n - 2}, middle)) return from + i;
                mask &= mask - 1;
            }
            if (from == limit - 32) return s.len;
            from = limit - from < 64 ? limit - 32 : from + 32;
        }
    }
#elif defined(SLOP_RVV)
    if (slop_has_rvv()) return slop_rvv_find_ascii_fold(s, from, limit, a, b, middle);
#endif
    for (; from < limit; ++from) {
        const uint8_t *p = s.data + from;
        if (slop_fold_ascii(p[0]) == a && slop_fold_ascii(p[n-1]) == b &&
            sl_ascii_eq((Bytes){p + 1, n - 2}, middle)) return from;
    }
    return s.len;
}

// Patterns belong to the program. Only the program thread compiles them.
// Use one intern table per engine and case mode. Keys are copied, so a
// caller may compile a pattern from bytes belonging to a temporary scope.
#include "collections.h"
typedef struct { size_t start, end; } SlopCapture;
static const SlopCapture slop_no_capture = {SIZE_MAX, SIZE_MAX};

// Both compilers return a null handle on a validation error. A normal
// compile has no error destination and keeps its fatal diagnostic.
static inline void *slop_pattern_failure(Bytes *error, const char *message) {
    require(error != NULL, message);
    if (!*message) message = "invalid regular expression";
    size_t n = strlen(message);
    uint8_t *text = slop_alloc_bytes(n);
    for (size_t i = 0; i < n; ++i)
        text[i] = message[i] == '\r' || message[i] == '\n' ? ' ' : (uint8_t)message[i];
    *error = (Bytes){text, n};
    return NULL;
}

#ifdef _WIN32
#include "win32_search.h"
#else
#include <errno.h>
#include "pcre.h"

typedef enum { SLOP_ERE, SLOP_PCRE_UTF, SLOP_PCRE_BYTES, SLOP_PATTERN_MODES } SlopPatternMode;

// REG_STARTEND accepts a slice, but some sanitizer wrappers call strlen
// before passing it to libc. Give these wrappers a terminated suffix with
// one preceding byte of context for C-locale word boundaries. Define
// SLOP_REGEXEC_COPY for other interceptors requiring the same workaround.
#ifndef SLOP_REGEXEC_COPY
#if defined(__SANITIZE_ADDRESS__) || defined(__SANITIZE_THREAD__) || defined(__SANITIZE_HWADDRESS__)
#define SLOP_REGEXEC_COPY
#elif defined(__has_feature)
#if __has_feature(address_sanitizer) || __has_feature(memory_sanitizer) || __has_feature(thread_sanitizer) || __has_feature(hwaddress_sanitizer)
#define SLOP_REGEXEC_COPY
#endif
#endif
#endif

#if defined(REG_STARTEND) && defined(SLOP_REGEXEC_COPY)
// In a single-byte locale, a simple ERE can consume at most one byte per
// source byte. Reserve one more for word assertions and the true end of
// input. Decline the bound for repeats, backreferences and collating
// elements. False positives here only select the full suffix copy.
static inline size_t slop_ere_copy_span(Bytes source) {
    if (MB_CUR_MAX != 1) return 0;
    for (size_t i = 0; i < source.len; ++i) {
        uint8_t c = source.data[i];
        if (c == '*' || c == '+' || c == '{') return 0;
        if (i && source.data[i-1] == '\\' && c >= '0' && c <= '9') return 0;
        if (i && source.data[i-1] == '[' && (c == '.' || c == '=')) return 0;
    }
    return source.len + 1;
}
#endif

typedef struct SlopPattern {
    regex_t regex;
#ifdef __APPLE__
    bool fold_references;
#endif
    bool refers;  // Has something like \1. An escaped backslash before a digit counts too.
#if defined(REG_STARTEND) && defined(SLOP_REGEXEC_COPY)
    size_t copy_span;
#endif
    size_t groups, references;
#ifdef SLOP_PCRE_NATIVE
    SlopPcreCode *pcre;
    bool byte_mode, jit;
    uint32_t lookbehind;
#endif
} *Pattern;
static struct {
    WordMap keys[2 * SLOP_PATTERN_MODES];
    Pattern *items;
    size_t len, cap;
} slop_patterns;

static inline void slop_release_patterns(void) {
#ifdef SLOP_PCRE_NATIVE
    slop_pcre_release_scratch();
#endif
    for (size_t i = 0; i < slop_patterns.len; ++i) {
        Pattern p = slop_patterns.items[i];
#ifdef SLOP_PCRE_NATIVE
        if (p->pcre) slop_pcre.code_free(p->pcre);
        else
#endif
        regfree(&p->regex);
        free(p);
    }
    free(slop_patterns.items);
#ifdef SLOP_PCRE_NATIVE
    if (slop_pcre.lib) dlclose(slop_pcre.lib);
#endif
}

static inline void slop_prepare_patterns(void) {
    // A standalone availability query can acquire a library handle even
    // when the program never compiles a pattern.
    static bool registered;
    if (registered) return;
    require(atexit(slop_release_patterns) == 0, "cannot register pattern cleanup");
    registered = true;
}

#if !defined(__wasi__) && !defined(SLOP_WASM_TARGET)
static inline bool sl_pcre_available(void) {
#ifdef SLOP_PCRE_NATIVE
    slop_prepare_patterns();
    return slop_pcre_open();
#else
    return false;
#endif
}
#endif

// Part of a POSIX pattern. It is empty if it can match nothing, and hollow
// counts the back references that can.
typedef struct {
    uint32_t cost, references, hollow;
    bool empty;
} SlopErePart;

static inline SlopErePart slop_ere_join(SlopErePart a, SlopErePart b, bool either) {
    uint32_t cost = either ? (a.cost > b.cost ? a.cost : b.cost) : a.cost + b.cost;
    return (SlopErePart){cost, a.references + b.references, a.hollow + b.hollow,
                         either ? a.empty || b.empty : a.empty && b.empty};
}

// glibc recurses for each nested group and through every run of parts that
// can match nothing. It also copies the part before an interval, so a pattern
// as short as (a?){30000} can use up the stack. Bound the longest run after
// copying. An anchor and one more copy or alternative cost 1, for at most one
// stack frame. A group, ?, * or + costs 10, because the memory that glibc
// needs grows with the square of a run.
//
// Matching recurses for each back reference on the way back through the text.
// If two of them in one repeat can both match nothing, it never stops. Set
// references to how many a repeat can match at each byte. The others match
// at most once.
static inline bool slop_ere_fits(Bytes s, size_t *references) {
    enum { COST = 40000, GROUPS = 1000, REFERENCES = 1000 };
    struct { SlopErePart all, row; uint32_t choices, number; } group[GROUPS + 1], *g = group;
    memset(g, 0, sizeof *g);
    g->row.empty = true;
    // The last part stays apart until we know whether it repeats.
    SlopErePart last = g->row;
    bool hollow[10] = {false};
    uint32_t groups = 0;
    for (size_t i = 0; i < s.len; ++i) {
        uint8_t c = s.data[i];
        if (c == '*' || c == '?' || c == '+' || c == '{') {
            // a+ is a followed by a*. In the same way, {m,} makes m copies
            // and one more that repeats. glibc reads {,n} as {0,n} and allows
            // a backslash before the comma.
            uint32_t least = c == '+', most = 0;
            bool open = c == '*' || c == '+';
            for (; c == '{' && i + 1 < s.len; ++i) {
                uint8_t d = s.data[i + 1];
                if (d == ',') {
                    least = most;
                    most = 0;
                    open = true;
                } else if (d >= '0' && d <= '9') {
                    most = most * 10 + d - '0';
                    if (most > COST) most = COST;
                } else if (d != '\\') {
                    if (d == '}') ++i;
                    break;
                }
            }
            if (c == '{' && !open) least = most;
            else if (most) open = false;
            uint32_t copies = open ? least + 1 : most > least ? most : c == '?' ? 1 : least;
            if (open && last.references) {
                if (last.hollow > 1) return false;
                if (*references <= last.hollow) *references = last.hollow + 1;
            }
            last.cost = c == '{' ? (last.cost + 1) * copies : last.cost * copies + 10;
            last.references *= copies;
            last.hollow *= copies;
            last.empty |= !least;
        } else {
            g->row = slop_ere_join(g->row, last, false);
            last = (SlopErePart){0};
            if (c == '(') {
                if (g == group + GROUPS) return false;
                memset(++g, 0, sizeof *g);
                g->row.empty = last.empty = true;
                g->number = ++groups;
            } else if (c == ')' && g > group) {
                last = slop_ere_join(g->all, g->row, true);
                last.cost += g->choices + 10;
                if (g->number < 10) hollow[g->number] = last.empty;
                --g;
            } else if (c == '|') {
                g->all = slop_ere_join(g->all, g->row, true);
                g->row = (SlopErePart){.empty = true};
                last.empty = true;
                g->choices += g > group;  // Only a group makes glibc step along the list.
            } else if (c == '^' || c == '$') {
                last = (SlopErePart){.cost = 1, .empty = true};
            } else if (c == '\\' && ++i < s.len) {
                c = s.data[i];
                if (c >= '1' && c <= '9') {
                    last = (SlopErePart){0, 1, hollow[c - '0'], hollow[c - '0']};
                } else if (c && strchr("<>bB`'", c)) last = (SlopErePart){.cost = 1, .empty = true};
            } else if (c == '[') {
                if (i + 1 < s.len && s.data[i + 1] == '^') ++i;
                if (i + 1 < s.len && s.data[i + 1] == ']') ++i;
                while (++i < s.len && s.data[i] != ']') {
                    // [:name:], [.x.] and [=x=] each end in the same mark and a bracket.
                    uint8_t mark = i + 1 < s.len ? s.data[i + 1] : 0;
                    if (s.data[i] != '[' || (mark != ':' && mark != '.' && mark != '=')) continue;
                    for (i += 2; i + 1 < s.len && (s.data[i] != mark || s.data[i + 1] != ']'); ++i) {}
                    ++i;
                }
            }
        }
        if (g->row.cost + last.cost > COST ||
            g->all.references + g->row.references + last.references > REFERENCES) return false;
    }
    return true;
}

static inline Pattern slop_compile_pattern(Bytes source, bool fold, SlopPatternMode mode, Bytes *error) {
    bool pcre = mode != SLOP_ERE;
    if (source.len > INT_MAX) return slop_pattern_failure(error, "regular expression too large");
    if (!source.len) source.data = (const uint8_t *)"";
    if (!pcre && sl_contains(source, 0))
        return slop_pattern_failure(error, "NUL in regular expression");
#ifndef SLOP_PCRE_NATIVE
    if (pcre) return slop_pattern_failure(error, "PCRE2 unavailable");
#endif
    WordMap *keys = &slop_patterns.keys[2 * mode + fold];
    size_t index = *keys ? sl_map_get(*keys, source) : 0;
    if (index) return slop_patterns.items[index - 1];
    size_t references = 0;
    if (!pcre && !slop_ere_fits(source, &references))
        return slop_pattern_failure(error, "regular expression too complex");
    slop_prepare_patterns();

    Pattern p;
#ifdef SLOP_PCRE_NATIVE
    if (pcre) {
        size_t groups = 0;
        bool bytes = mode == SLOP_PCRE_BYTES, jit = false;
        uint32_t lookbehind = UINT32_MAX;
        SlopPcreCode *code = slop_pcre_compile(source, fold, bytes, &groups, &jit, &lookbehind,
                                               error);
        if (!code) return NULL;
        p = malloc(sizeof *p);
        if (!p) slop_pcre.code_free(code);
        require(p != NULL, "out of memory");
        p->pcre = code;
        p->byte_mode = bytes;
        p->jit = jit;
        p->lookbehind = lookbehind;
        p->groups = groups;
    } else
#endif
    {
        p = slop_zero_array(1, sizeof *p);
        char *text = malloc(source.len + 1);
        if (!text) free(p);
        require(text != NULL, "out of memory");
        memcpy(text, source.data, source.len);
        text[source.len] = 0;
#ifdef __APPLE__
        // Darwin rejects an empty ERE. Zero repetitions match at every
        // offset without introducing a capture or anchoring the match.
        // REG_ENHANCED supplies word boundaries and ERE backreferences.
        int rc = regcomp(&p->regex, source.len ? text : "x{0}",
                         REG_EXTENDED | REG_ENHANCED | (fold ? REG_ICASE : 0));
#else
        int rc = regcomp(&p->regex, text, REG_EXTENDED | (fold ? REG_ICASE : 0));
#endif
        free(text);
        if (rc) {
            char reason[160];
            regerror(rc, &p->regex, reason, sizeof reason);
            free(p);
            return slop_pattern_failure(error, reason);
        }
        p->groups = p->regex.re_nsub;
        p->references = references;
        for (size_t i = 1; i < source.len && !p->refers; ++i)
            p->refers = source.data[i-1] == '\\' && source.data[i] >= '1' && source.data[i] <= '9';
#ifdef __APPLE__
        // Darwin applies REG_ICASE to the group but compares its reference
        // byte for byte. Fold the subject without changing any offsets.
        p->fold_references = fold && p->refers;
#endif
#if defined(REG_STARTEND) && defined(SLOP_REGEXEC_COPY)
        p->copy_span = slop_ere_copy_span(source);
#endif
    }
    // Only a successfully compiled pattern may allocate a permanent key.
    if (slop_patterns.len == slop_patterns.cap)
        slop_patterns.items = slop_grow_array(slop_patterns.items, &slop_patterns.cap,
                                            add(slop_patterns.len, 1), sizeof(Pattern));
    slop_patterns.items[slop_patterns.len++] = p;
    if (!*keys) *keys = slop_word_map_in(&slop_root_arena);
    sl_map_put(*keys, source, slop_patterns.len);
    return p;
}

static inline Pattern sl_regex_compile(Bytes source, bool fold) {
    return slop_compile_pattern(source, fold, SLOP_ERE, NULL);
}

static inline Pattern sl_pcre_compile(Bytes source, bool fold) {
    return slop_compile_pattern(source, fold, SLOP_PCRE_UTF, NULL);
}

static inline Pattern sl_pcre_bytes_compile(Bytes source, bool fold) {
    return slop_compile_pattern(source, fold, SLOP_PCRE_BYTES, NULL);
}

static inline Bytes sl_regex_error(Bytes source, bool fold) {
    Bytes error = {(const uint8_t *)"", 0};
    slop_compile_pattern(source, fold, SLOP_ERE, &error);
    return error;
}

static inline Bytes sl_pcre_error(Bytes source, bool fold) {
    Bytes error = {(const uint8_t *)"", 0};
    slop_compile_pattern(source, fold, SLOP_PCRE_UTF, &error);
    return error;
}

static inline Bytes sl_pcre_bytes_error(Bytes source, bool fold) {
    Bytes error = {(const uint8_t *)"", 0};
    slop_compile_pattern(source, fold, SLOP_PCRE_BYTES, &error);
    return error;
}

enum { SLOP_CAPTURE_SLOTS = 33 };

typedef struct {
    const regex_t *regex;
    const char *text;
    regmatch_t *matches;
    size_t count;
    int flags, result, error;
} SlopRegexSearch;

static inline void *slop_regex_search(void *data) {
    SlopRegexSearch *search = data;
    errno = 0;
    search->result = regexec(search->regex, search->text, search->count, search->matches, search->flags);
    search->error = errno;
    return NULL;
}

// Search in a thread with a stack of its own. Only the pages it uses take memory.
static inline bool slop_regex_apart(SlopRegexSearch *search, size_t stack) {
#if defined(__wasi__) || defined(SLOP_WASM_TARGET)
    (void)search, (void)stack;
    return false;
#else
    pthread_t thread;
    pthread_attr_t options;
    if (pthread_attr_init(&options)) return false;
    bool started = !pthread_attr_setstacksize(&options, stack) &&
                   !pthread_create(&thread, &options, slop_regex_search, search);
    pthread_attr_destroy(&options);
    return started && !pthread_join(thread, NULL);
#endif
}

// glibc can use about 420 bytes of stack for each back reference that a repeat
// matches. The caller's stack has room for 8,192 of them.
static inline int slop_regexec(Pattern p, const char *text, size_t len, size_t count,
                               regmatch_t *matches, int flags) {
    SlopRegexSearch search = {&p->regex, text, matches, count, flags, 0, 0};
    regmatch_t again = {0};
#ifdef REG_STARTEND
    again.rm_so = matches[0].rm_so;
    again.rm_eo = matches[0].rm_eo;
#endif
    if (!p->references || len <= 8192 / p->references) slop_regex_search(&search);
    else require(len <= ((size_t)1 << 20) / p->references &&
                 slop_regex_apart(&search, len * p->references * 1024),
                 "text too long for a pattern that repeats a back reference");
    // glibc reports allocation failure as a miss. A successful allocation can
    // also leave ENOMEM behind, so accept a miss only if a second search
    // confirms it cleanly. With back references even a match can be wrong.
    if (search.error != ENOMEM || (search.result != REG_NOMATCH && !p->refers)) return search.result;
    if (p->refers) return REG_ESPACE;
    search.matches = &again;
    search.count = 1;
    slop_regex_search(&search);
    return search.result == REG_NOMATCH && search.error != ENOMEM ? REG_NOMATCH : REG_ESPACE;
}

// ^ and $ refer to the entire slice. Searching from a later byte does not
// create a new beginning. Reporting an empty capture is different from a
// missing one, including when it lies precisely at the end of the slice.
//
// Without REG_STARTEND the subject is a C string beginning at 'from'.
// Reject NULs in that suffix. The engine cannot see prior word context.
static inline bool slop_posix_exec(Pattern p, Bytes s, size_t from, bool terminated,
                                  SlopCapture *spans, size_t count) {
    int flags = from ? REG_NOTBOL : 0;
    bool copy_input = !terminated;
#if defined(REG_STARTEND) && !defined(SLOP_REGEXEC_COPY)
    size_t base = 0;
    copy_input = false;
#elif defined(REG_STARTEND)
    size_t base = from ? from - 1 : 0;
#else
    size_t base = from;
    require(memchr(s.data + from, 0, s.len - from) == NULL,
            "binary regex subjects require REG_STARTEND");
#endif
#ifdef __APPLE__
    if (p->fold_references) copy_input = true;
#endif
    regmatch_t local[SLOP_CAPTURE_SLOTS];
    regmatch_t *matches = count <= SLOP_CAPTURE_SLOTS ? local :
                          slop_zero_array(count, sizeof *matches);
    size_t length = s.len - base, n = length;
#if defined(REG_STARTEND) && defined(SLOP_REGEXEC_COPY)
    if (copy_input && p->copy_span && n > 128) n = 128;
#endif
    int rc;
    for (;;) {
        const char *subject = (const char *)s.data + base;
        char *copy = NULL;
        if (copy_input) {
            copy = malloc(add(n, 1));
            require(copy != NULL, "out of memory");
            if (n) memcpy(copy, subject, n);
#ifdef __APPLE__
            if (p->fold_references) {
                for (size_t i = 0; i < n; ++i) copy[i] = (char)slop_fold_ascii((uint8_t)copy[i]);
            }
#endif
            copy[n] = 0;
            subject = copy;
        }
#ifdef REG_STARTEND
        matches[0].rm_so = (regoff_t)(from - base);
        matches[0].rm_eo = (regoff_t)n;
        flags |= REG_STARTEND;
#endif
        rc = slop_regexec(p, subject, n - (from - base), count, matches,
                          flags | (n < length ? REG_NOTEOL : 0));
        free(copy);
#if defined(REG_STARTEND) && defined(SLOP_REGEXEC_COPY)
        if (n == length || (rc && rc != REG_NOMATCH)) break;
        // Every match starting at or before this one fits, so later
        // bytes cannot change which match is leftmost and longest.
        if (!rc && n >= p->copy_span && (size_t)matches[0].rm_so <= n - p->copy_span) break;
        n = n > length / 2 ? length : 2 * n;
#else
        break;
#endif
    }
    if (rc == 0) {
        for (size_t i = 0; i < count; ++i) {
            if (matches[i].rm_so < 0) continue;
            size_t lo = (size_t)matches[i].rm_so, hi = (size_t)matches[i].rm_eo;
            if (lo > hi || hi > n) {
                rc = REG_ESPACE;
                break;
            }
            spans[i] = (SlopCapture){base + lo, base + hi};
        }
    }
    if (matches != local) free(matches);
    return rc == 0 || rc == REG_NOMATCH;
}

static inline SlopCapture slop_capture(Pattern p, Bytes s, size_t from, size_t group) {
    require(from <= s.len, "regex offset out of range");
    if (group > p->groups) return slop_no_capture;
#ifdef SLOP_PCRE_NATIVE
    bool pcre = p->pcre != NULL;
#else
    bool pcre = false;
#endif
    if (!pcre) require(s.len <= INT_MAX, "regular expression input too large");
    // Keep one answer per thread, keyed by contents. Stream buffers may
    // reuse the same pointer for different lines. Long subjects and groups
    // beyond the first 32 still work, using short-lived scratch space.
    static _Thread_local struct {
        Pattern pattern;
        size_t len, from, count;
        SlopCapture spans[SLOP_CAPTURE_SLOTS];
        uint8_t text[512];
    } last;
    bool small = s.len < sizeof last.text && group < SLOP_CAPTURE_SLOTS;
    if (small && last.pattern == p && last.len == s.len && last.from == from &&
        group < last.count && !memcmp(last.text, s.data, s.len))
        return last.spans[group];

    // A plain POSIX search can skip the cost of reconstructing subgroups.
    size_t count = group + 1;
    if (small && (group || pcre))
        count = p->groups < SLOP_CAPTURE_SLOTS ? p->groups + 1 : SLOP_CAPTURE_SLOTS;
    SlopCapture *spans = count <= SLOP_CAPTURE_SLOTS ? last.spans :
                         slop_zero_array(count, sizeof *spans);
    last.pattern = NULL;
    for (size_t i = 0; i < count; ++i) spans[i] = slop_no_capture;

    // The small cache's private copy also serves C-string regex engines.
    if (small) {
        memcpy(last.text, s.data, s.len);
        last.text[s.len] = 0;
        s.data = last.text;
    }
    bool ok;
#ifdef SLOP_PCRE_NATIVE
    if (pcre) ok = slop_pcre_exec(p->pcre, p->groups, p->byte_mode, p->jit, p->lookbehind,
                                  s, from, spans, count);
    else
#endif
    ok = slop_posix_exec(p, s, from, small, spans, count);
    SlopCapture answer = spans[group];
    if (spans != last.spans) free(spans);
    if (small) {
        last.pattern = p;
        last.len = s.len;
        last.from = from;
        last.count = count;
    }
    require(ok, "regex match failed");
    return answer;
}
#endif

static inline size_t sl_regex_capture_start(Pattern p, Bytes s, size_t from, size_t group) {
    return slop_capture(p, s, from, group).start;
}

static inline size_t sl_regex_capture_end(Pattern p, Bytes s, size_t from, size_t group) {
    return slop_capture(p, s, from, group).end;
}

static inline bool sl_regex_found(Pattern p, Bytes s, size_t from) {
    return sl_regex_capture_start(p, s, from, 0) != SIZE_MAX;
}

static inline bool sl_regex_test(Pattern p, Bytes s) {
    return sl_regex_found(p, s, 0);
}

// The original search accessors use s.len as a sentinel. Call regex_found
// to distinguish a zero-width match at EOF.
static inline size_t sl_regex_start(Pattern p, Bytes s, size_t from) {
    size_t start = sl_regex_capture_start(p, s, from, 0);
    return start == SIZE_MAX ? s.len : start;
}

static inline size_t sl_regex_end(Pattern p, Bytes s, size_t from) {
    size_t end = sl_regex_capture_end(p, s, from, 0);
    return end == SIZE_MAX ? s.len : end;
}

#ifndef _WIN32
static inline bool slop_fnmatch(Bytes pattern, Bytes text, bool fold) {
    size_t n = add(add(pattern.len, text.len), 2);
    char local[512];
    char *expr = n <= sizeof local ? local : malloc(n);
    require(expr != NULL, "out of memory");
    char *value = expr + pattern.len + 1;
    memcpy(expr, pattern.data, pattern.len);
    expr[pattern.len] = 0;
    memcpy(value, text.data, text.len);
    value[text.len] = 0;
    int flags = 0;
#ifdef FNM_CASEFOLD
    if (fold) flags = FNM_CASEFOLD;
#else
    if (fold) {
        for (size_t i = 0; i < n; ++i) expr[i] = (char)slop_fold_ascii((uint8_t)expr[i]);
    }
#endif
    int rc = fnmatch(expr, value, flags);
    if (expr != local) free(expr);
    require(rc == 0 || rc == FNM_NOMATCH, "glob match failed");
    return rc == 0;
}
#endif

// POSIX fnmatch without FNM_PATHNAME, so the caller chooses whether to
// match a basename or a path. Slop programs use the C locale. A pattern
// with only a single '*' wildcard needs just two bounded comparisons.
static inline bool sl_glob_test(Bytes pattern, Bytes text, bool fold) {
    require(!sl_contains(pattern, 0) && !sl_contains(text, 0), "NUL in glob or subject");
    size_t star = pattern.len;
    for (size_t i = 0; i < pattern.len; ++i) {
        uint8_t c = pattern.data[i];
        if (c == '*' && star == pattern.len) star = i;
        else if (c == '*' || c == '?' || c == '[' || c == '\\')
            return slop_fnmatch(pattern, text, fold);
    }
    if (star == pattern.len) return fold ? sl_ascii_eq(pattern, text) : equal(pattern, text);
    if (pattern.len - 1 > text.len) return false;
    size_t tail = pattern.len - star - 1;
    Bytes a = slice(pattern, 0, star), b = slice(pattern, star + 1, pattern.len);
    if (!fold) return sl_starts_with(text, 0, a) && sl_starts_with(text, text.len - tail, b);
    return sl_ascii_eq(a, slice(text, 0, star)) &&
           sl_ascii_eq(b, slice(text, text.len - tail, text.len));
}

#endif
