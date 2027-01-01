// Compare 64 bytes at once. Bit k of a result stands for s[from + k].
#ifndef SLOP_MARKS_H
#define SLOP_MARKS_H

// Each lane sets the bits from `at` for matching bytes from p + at.
// On x86, combine two comparisons before packing the bits. A single
// search passes the same byte twice so the compiler drops one comparison.
#if defined(__AVX2__)
#include <immintrin.h>
#define SLOP_PAIR(p, c, d) (slop_lane(p, 0, c, d) | slop_lane(p, 32, c, d))
static inline uint64_t slop_lane(const uint8_t *p, unsigned at, uint8_t c, uint8_t d) {
    __m256i bytes = _mm256_loadu_si256((const __m256i *)(const void *)(p + at));
    __m256i equal = _mm256_cmpeq_epi8(bytes, _mm256_set1_epi8((char)c));
    equal = _mm256_or_si256(equal, _mm256_cmpeq_epi8(bytes, _mm256_set1_epi8((char)d)));
    return (uint64_t)(uint32_t)_mm256_movemask_epi8(equal) << at;
}
#elif defined(__SSE2__)
#include <emmintrin.h>
#define SLOP_PAIR(p, c, d) (slop_lane(p, 0, c, d) | slop_lane(p, 16, c, d) | slop_lane(p, 32, c, d) | slop_lane(p, 48, c, d))
static inline uint64_t slop_lane(const uint8_t *p, unsigned at, uint8_t c, uint8_t d) {
    __m128i bytes = _mm_loadu_si128((const __m128i *)(const void *)(p + at));
    __m128i equal = _mm_cmpeq_epi8(bytes, _mm_set1_epi8((char)c));
    equal = _mm_or_si128(equal, _mm_cmpeq_epi8(bytes, _mm_set1_epi8((char)d)));
    return (uint64_t)(unsigned)_mm_movemask_epi8(equal) << at;
}
#elif defined(__ARM_NEON) && defined(__AARCH64EL__)
#include <arm_neon.h>
#define SLOP_LANES(p, c) slop_lanes(p, c)
static inline uint64_t slop_lanes(const uint8_t *p, uint8_t c) {
    // Each byte of eight keeps a different bit. Adding neighbors three times packs 64 of them.
    const uint8x16_t bits = vreinterpretq_u8_u64(vdupq_n_u64(UINT64_C(0x8040201008040201)));
    uint8x16_t want = vdupq_n_u8(c), kept[4];
    for (unsigned i = 0; i < 4; ++i) kept[i] = vandq_u8(vceqq_u8(vld1q_u8(p + 16 * i), want), bits);
    uint8x16_t sum = vpaddq_u8(vpaddq_u8(kept[0], kept[1]), vpaddq_u8(kept[2], kept[3]));
    return vgetq_lane_u64(vreinterpretq_u64_u8(vpaddq_u8(sum, sum)), 0);
}
#elif __riscv_v_min_vlen >= 128 && __riscv_v_elen >= 64 && __riscv_v_intrinsic >= 12000
#include <riscv_vector.h>
static inline uint64_t slop_mark_most(const uint8_t *p, size_t left, Bytes set) {
    // Four registers hold 64 bytes or more, whatever their size. Load only the bytes that are left.
    size_t n = left < 64 ? left : 64;
    if (!set.len) return 0;
    vuint8m4_t bytes = __riscv_vle8_v_u8m4(p, n);
    vbool2_t hits = __riscv_vmseq_vx_u8m4_b2(bytes, set.data[0], n);
    for (size_t i = 1; i < set.len; ++i)
        hits = __riscv_vmor_mm_b2(hits, __riscv_vmseq_vx_u8m4_b2(bytes, set.data[i], n), n);
    // A comparison already packs its answers into bits. Those past n can hold anything.
    return __riscv_vmv_x_s_u64m1_u64(__riscv_vreinterpret_v_b2_u64m1(hits)) & (~UINT64_C(0) >> (64 - n));
}
#define SLOP_MARK_MOST
#else
#define SLOP_LANES(p, c) (slop_lane(p, 0, c) | slop_lane(p, 8, c) | slop_lane(p, 16, c) | slop_lane(p, 24, c) | \
                          slop_lane(p, 32, c) | slop_lane(p, 40, c) | slop_lane(p, 48, c) | slop_lane(p, 56, c))
static inline uint64_t slop_lane(const uint8_t *p, unsigned at, uint8_t c) {
    const uint64_t ones = UINT64_C(0x0101010101010101), low = ones * 0x7f;
    p += at;
    // The first byte goes to the bottom. Compilers make one load of this. A loop can stay a loop.
    uint64_t x = (uint64_t)p[0] | (uint64_t)p[1] << 8 | (uint64_t)p[2] << 16 | (uint64_t)p[3] << 24 |
                 (uint64_t)p[4] << 32 | (uint64_t)p[5] << 40 | (uint64_t)p[6] << 48 | (uint64_t)p[7] << 56;
    // A byte that equals c is now zero. In any other, the sum or x itself has the top bit.
    x ^= ones * c;
    x = ~(((x & low) + low) | x | low);
    // Collect the eight top bits. No two products of single bits meet, so nothing carries.
    return (x >> 7) * UINT64_C(0x0102040810204080) >> 56 << at;
}
#endif

#ifdef SLOP_PAIR
#define SLOP_LANES(p, c) SLOP_PAIR(p, c, c)
#endif

#ifndef SLOP_MARK_MOST
static inline uint64_t slop_mark_set(const uint8_t *p, Bytes set) {
#ifdef SLOP_PAIR
    if (set.len == 2) return SLOP_PAIR(p, set.data[0], set.data[1]);
#endif
    uint64_t out = 0;
    for (size_t i = 0; i < set.len; ++i) out |= SLOP_LANES(p, set.data[i]);
    return out;
}

// Copy the last bytes first, because a lane would read past the end. These two
// stay out of the loops that call them, which then need no buffer of their own.
__attribute__((noinline)) static uint64_t slop_mark_tail(const uint8_t *p, size_t left, Bytes set) {
    uint8_t tail[64] = {0};
    for (size_t i = 0; i < left; ++i) tail[i] = p[i];
    return slop_mark_set(tail, set) & ((UINT64_C(1) << left) - 1);
}
__attribute__((noinline)) static uint64_t slop_mark_tail_byte(const uint8_t *p, size_t left, uint8_t c) {
    return slop_mark_tail(p, left, (Bytes){&c, 1});
}

static inline uint64_t slop_mark_most(const uint8_t *p, size_t left, Bytes set) {
    return left < 64 ? slop_mark_tail(p, left, set) : slop_mark_set(p, set);
}
#endif

// Mark the bytes of s from `from` that are in the set. Bits past the end stay off.
static inline uint64_t sl_mark_any(Bytes s, size_t from, Bytes set) {
    require(from <= s.len, "search offset out of range");
    size_t left = s.len - from;
    if (!left) return 0;
    return slop_mark_most(s.data + from, left, set);
}

static inline uint64_t sl_mark_byte(Bytes s, size_t from, uint8_t c) {
    require(from <= s.len, "search offset out of range");
    size_t left = s.len - from;
    if (!left) return 0;
#ifdef SLOP_MARK_MOST
    return slop_mark_most(s.data + from, left, (Bytes){&c, 1});
#else
    return left < 64 ? slop_mark_tail_byte(s.data + from, left, c) : SLOP_LANES(s.data + from, c);
#endif
}

// The position of the lowest bit that is on, or 64 without one.
static inline size_t sl_trailing_zeros(uint64_t m) {
#if defined(__GNUC__) || defined(__clang__)
    return m ? (size_t)__builtin_ctzll(m) : 64;
#else
    size_t n = 0;
    while (n < 64 && !(m >> n & 1)) ++n;
    return n;
#endif
}

#undef SLOP_PAIR
#undef SLOP_LANES
#undef SLOP_MARK_MOST
#endif
