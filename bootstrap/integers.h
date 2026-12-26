#ifndef SLOP_INTEGERS_H
#define SLOP_INTEGERS_H

#include <stddef.h>

_Static_assert(PTRDIFF_MIN >= INT64_MIN && PTRDIFF_MAX <= INT64_MAX && SIZE_MAX <= UINT64_MAX,
               "Slop integer conversions require at most 64-bit isize and usize");

// Signed wrapping decodes the low bits without an implementation-defined
// conversion of a large unsigned value to a signed type.
_Static_assert(PTRDIFF_MIN == -PTRDIFF_MAX - 1, "isize requires two's complement");
static inline int64_t slop_int_signed_bits(uint64_t bits, int64_t hi) {
    uint64_t mask = (uint64_t)hi * 2 + 1;
    bits &= mask;
    return bits <= (uint64_t)hi ? (int64_t)bits : -1 - (int64_t)(mask - bits);
}

// Does the result fit? On native targets GCC and Clang can read the
// processor's overflow flag, which needs no division for a product. Otherwise
// compare the operands with the limits. WebAssembly has no such flag, and
// neither has the model that checks the code of a linked command. The model for
// a linked library has one, but some products then take too much work to prove.
#if defined(__SIZEOF_INT128__) && !defined(__wasm__) && !defined(SLOP_WASM_STANDALONE) && \
    !defined(SLOP_VERIFIED_LIBRARY) && !defined(SLOP_VERIFIED_COMMAND)
// Fallible operators keep the value returned with the flag. Recomputing
// it after a separate check can make Clang emit extra range comparisons.
#define SLOP_FALLIBLE_OP(R, T, name, kind, op) \
SL_LOCAL R slop_try_##R##_##kind(T a, T b) { \
    T n; \
    if (__builtin_##kind##_overflow(a, b, &n)) \
        return (R){.tag=2, .data.p_Err={.tag=1}}; \
    return (R){.tag=1, .data.p_Ok=n}; \
}

#define SLOP_INT_FITS(T, kind, a, b, compare) (!__builtin_##kind##_overflow(a, b, &(T){0}))
// A compiler that knows the sign of an operand can drop half of the comparison
// for a sum or difference. A loop over bytes can then use SIMD instructions,
// which no compiler manages with the flag.
#define SLOP_INT_SUM_FITS(T, kind, a, b, compare) \
    (__builtin_constant_p((a) >= 0) || __builtin_constant_p((b) >= 0) \
     ? (compare) : SLOP_INT_FITS(T, kind, a, b, compare))
// Processors have a saturating SIMD instruction for i8 and i16. Clang and
// GCC 15 recognize this form. Wider types use SIMD only for comparisons.
#if defined(__clang__) || __GNUC__ >= 15
#define SLOP_INT_SATURATE(T, kind, a, b, lo, hi) \
    if (sizeof(T) < 4) { \
        T n; \
        if (__builtin_##kind##_overflow(a, b, &n)) return (T)(a < 0 ? lo : hi); \
        return n; \
    }
#endif
#else
#define SLOP_FALLIBLE_OP(R, T, name, kind, op) \
SL_LOCAL R slop_try_##R##_##kind(T a, T b) { \
    if (!slop_int_##name##_fits_##kind(a, b)) \
        return (R){.tag=2, .data.p_Err={.tag=1}}; \
    return (R){.tag=1, .data.p_Ok=(T)(a op b)}; \
}

#define SLOP_INT_FITS(T, kind, a, b, compare) (compare)
#define SLOP_INT_SUM_FITS SLOP_INT_FITS
#endif
#ifndef SLOP_INT_SATURATE
#define SLOP_INT_SATURATE(T, kind, a, b, lo, hi)
#endif

// Only divide the lower bound by a positive number. MIN / -1 overflows.
static inline bool slop_int_can_mul(int64_t a, int64_t b, int64_t lo, int64_t hi) {
    if (a > 0) return b > 0 ? a <= hi / b : b >= lo / a;
    if (a < 0) return b > 0 ? a >= lo / b : b >= hi / a;
    return true;
}

// Evaluate operands once. `fits` guards the operations that stop on overflow.
// For wrapping, widen before arithmetic so even u16 products avoid signed
// integer promotion. Keeping the low bits commutes with reduction mod 2^64.
#define SLOP_INT_OP(name, T, kind, op, fits, saturate, limit, message) \
static inline bool slop_int_##name##_fits_##kind(T a, T b) { \
    return fits; \
} \
static inline T slop_int_##name##_##kind(T a, T b) { \
    require(slop_int_##name##_fits_##kind(a, b), message); \
    return (T)(a op b); \
} \
static inline T slop_int_##name##_sat_##kind(T a, T b) { \
    saturate \
    if (!slop_int_##name##_can_##kind(a, b)) return (T)(limit); \
    return (T)(a op b); \
} \
static inline T slop_int_##name##_wrap_##kind(T a, T b) { \
    return slop_int_##name##_bits((uint64_t)a op (uint64_t)b); \
}

// Work on a 64-bit copy and keep the low bits, as wrapping does.
#define SLOP_INT_BITS(name, T) \
static inline T slop_int_##name##_and(T a, T b) { \
    return slop_int_##name##_bits((uint64_t)a & (uint64_t)b); \
} \
static inline T slop_int_##name##_or(T a, T b) { \
    return slop_int_##name##_bits((uint64_t)a | (uint64_t)b); \
} \
static inline T slop_int_##name##_xor(T a, T b) { \
    return slop_int_##name##_bits((uint64_t)a ^ (uint64_t)b); \
} \
static inline T slop_int_##name##_not(T a) { \
    return slop_int_##name##_bits(~(uint64_t)a); \
} \
static inline T slop_int_##name##_shl(T a, uint64_t n) { \
    require(n < 8 * sizeof(T), "shift count out of range"); \
    return slop_int_##name##_bits((uint64_t)a << n); \
}

// The compiler instantiates these only for Result[T,Overflow]. Its error
// payload is an ordinary, single-variant sum with no data.
#define SLOP_FALLIBLE_INTS(R, T, name) \
SLOP_FALLIBLE_OP(R, T, name, add, +) \
SLOP_FALLIBLE_OP(R, T, name, sub, -) \
SLOP_FALLIBLE_OP(R, T, name, mul, *)

#define SLOP_SIGNED_INT(name, T, lo, hi) \
static inline T slop_int_##name##_bits(uint64_t bits) { \
    return (T)slop_int_signed_bits(bits, hi); \
} \
static inline bool slop_int_##name##_can_add(T a, T b) { \
    return b > 0 ? a <= hi - b : a >= lo - b; \
} \
static inline bool slop_int_##name##_can_sub(T a, T b) { \
    return b > 0 ? a >= lo + b : a <= hi + b; \
} \
static inline bool slop_int_##name##_can_mul(T a, T b) { \
    return SLOP_INT_FITS(T, mul, a, b, slop_int_can_mul(a, b, lo, hi)); \
} \
SLOP_INT_BITS(name, T) \
static inline T slop_int_##name##_shr(T a, uint64_t n) { \
    require(n < 8 * sizeof(T), "shift count out of range"); \
    uint64_t bits = (uint64_t)a; \
    /* Copy the sign down, without relying on what C does. */ \
    return slop_int_##name##_bits(a < 0 ? ~(~bits >> n) : bits >> n); \
} \
SLOP_INT_OP(name, T, add, +, SLOP_INT_SUM_FITS(T, add, a, b, slop_int_##name##_can_add(a, b)), \
            SLOP_INT_SATURATE(T, add, a, b, lo, hi), b > 0 ? hi : lo, "addition overflow") \
SLOP_INT_OP(name, T, sub, -, SLOP_INT_SUM_FITS(T, sub, a, b, slop_int_##name##_can_sub(a, b)), \
            SLOP_INT_SATURATE(T, sub, a, b, lo, hi), b > 0 ? lo : hi, "subtraction overflow") \
SLOP_INT_OP(name, T, mul, *, slop_int_##name##_can_mul(a, b), , \
            (a < 0) == (b < 0) ? hi : lo, "multiplication overflow") \
static inline T slop_int_##name##_div(T a, T b) { \
    require(b != 0, "division by zero"); \
    require(a != lo || b != -1, "division overflow"); \
    return (T)(a / b); \
} \
static inline T slop_int_##name##_rem(T a, T b) { \
    require(b != 0, "remainder by zero"); \
    require(a != lo || b != -1, "remainder overflow"); \
    return (T)(a % b); \
} \
static inline T slop_int_##name##_neg(T a) { \
    require(a != lo, "negation overflow"); \
    return (T)-a; \
} \
static inline T slop_int_##name##_from_signed(int64_t n) { \
    require(n >= lo && n <= hi, "integer conversion out of range"); \
    return (T)n; \
} \
static inline T slop_int_##name##_from_unsigned(uint64_t n) { \
    require(n <= hi, "integer conversion out of range"); \
    return (T)n; \
}

SLOP_SIGNED_INT(i8, int8_t, INT8_MIN, INT8_MAX)
SLOP_SIGNED_INT(i16, int16_t, INT16_MIN, INT16_MAX)
SLOP_SIGNED_INT(i32, int32_t, INT32_MIN, INT32_MAX)
SLOP_SIGNED_INT(i64, int64_t, INT64_MIN, INT64_MAX)
SLOP_SIGNED_INT(isize, ptrdiff_t, PTRDIFF_MIN, PTRDIFF_MAX)
#undef SLOP_SIGNED_INT
#undef SLOP_INT_FITS
#undef SLOP_INT_SUM_FITS
#undef SLOP_INT_SATURATE

// LLVM may turn x <= UINT64_MAX / d into a double-width multiply
// that needs __multi3. A standalone Wasm module has no such helper.
// For 0 < d <= hi, (hi-d)/d + 1 is the same floor quotient. Apply
// this only to a known maximum so general division stays one operation.
#if defined(SLOP_WASM_STANDALONE) && (defined(__clang__) || defined(__GNUC__))
#define SLOP_UINT_DIV(n, d, hi) \
    (((hi) == UINT64_MAX && __builtin_constant_p(n) && (n) == (hi)) \
     ? ((hi) - (d)) / (d) + 1 : (n) / (d))
#else
#define SLOP_UINT_DIV(n, d, hi) ((n) / (d))
#endif

#define SLOP_UNSIGNED_INT(name, T, hi) \
static inline T slop_int_##name##_bits(uint64_t bits) { \
    return (T)bits; \
} \
static inline bool slop_int_##name##_can_add(T a, T b) { \
    return a <= hi - b; \
} \
static inline bool slop_int_##name##_can_sub(T a, T b) { \
    return a >= b; \
} \
static inline bool slop_int_##name##_can_mul(T a, T b) { \
    return !b || a <= SLOP_UINT_DIV(hi, b, hi); \
} \
SLOP_INT_BITS(name, T) \
static inline T slop_int_##name##_shr(T a, uint64_t n) { \
    require(n < 8 * sizeof(T), "shift count out of range"); \
    return (T)((uint64_t)a >> n); \
} \
SLOP_INT_OP(name, T, add, +, slop_int_##name##_can_add(a, b), , hi, "addition overflow") \
SLOP_INT_OP(name, T, sub, -, slop_int_##name##_can_sub(a, b), , 0, "subtraction underflow") \
SLOP_INT_OP(name, T, mul, *, slop_int_##name##_can_mul(a, b), , hi, "multiplication overflow") \
static inline T slop_int_##name##_div(T a, T b) { \
    require(b != 0, "division by zero"); \
    return (T)SLOP_UINT_DIV(a, b, hi); \
} \
static inline T slop_int_##name##_rem(T a, T b) { \
    require(b != 0, "remainder by zero"); \
    return (T)(a % b); \
} \
static inline T slop_int_##name##_from_signed(int64_t n) { \
    require(n >= 0 && (uint64_t)n <= hi, "integer conversion out of range"); \
    return (T)n; \
} \
static inline T slop_int_##name##_from_unsigned(uint64_t n) { \
    require(n <= hi, "integer conversion out of range"); \
    return (T)n; \
}

SLOP_UNSIGNED_INT(u8, uint8_t, UINT8_MAX)
SLOP_UNSIGNED_INT(u16, uint16_t, UINT16_MAX)
SLOP_UNSIGNED_INT(u32, uint32_t, UINT32_MAX)
SLOP_UNSIGNED_INT(u64, uint64_t, UINT64_MAX)
SLOP_UNSIGNED_INT(usize, size_t, SIZE_MAX)
#undef SLOP_INT_OP
#undef SLOP_INT_BITS
#undef SLOP_UINT_DIV
#undef SLOP_UNSIGNED_INT

// Keep all 64 bits even when the target's size_t is narrower.
static inline void slop_int_write_unsigned(uint64_t n) {
    uint8_t buf[20];
    size_t i = sizeof buf;
    do {
        buf[--i] = (uint8_t)('0' + n % 10);
        n /= 10;
    } while (n);
    sl_print_bytes((Bytes){buf + i, sizeof buf - i});
}

static inline void slop_int_write_signed(int64_t n) {
    if (n < 0) {
        sl_write_byte('-');
        // Form the magnitude without negating INT64_MIN.
        slop_int_write_unsigned((uint64_t)(-(n + 1)) + 1);
    } else {
        slop_int_write_unsigned((uint64_t)n);
    }
}

static inline void slop_int_print_unsigned(uint64_t n) {
    slop_int_write_unsigned(n);
    sl_write_byte('\n');
}

static inline void slop_int_print_signed(int64_t n) {
    slop_int_write_signed(n);
    sl_write_byte('\n');
}

#endif
