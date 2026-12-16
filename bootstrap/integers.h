#ifndef SLOP_INTEGERS_H
#define SLOP_INTEGERS_H

#include <stddef.h>

_Static_assert(PTRDIFF_MIN >= INT64_MIN && PTRDIFF_MAX <= INT64_MAX && SIZE_MAX <= UINT64_MAX,
               "Slop integer conversions require at most 64-bit isize and usize");

// Check the bounds before evaluating the operation. In particular, only
// divide the lower bound by a positive number, since MIN / -1 overflows.
static inline int64_t slop_int_mul(int64_t a, int64_t b, int64_t lo, int64_t hi) {
    if (a > 0) require(b > 0 ? a <= hi / b : b >= lo / a, "multiplication overflow");
    if (a < 0) require(b > 0 ? a >= lo / b : b >= hi / a, "multiplication overflow");
    return a * b;
}

// Generate typed functions so even a narrow result has its Slop type and
// argument expressions are evaluated exactly once.
#define SLOP_SIGNED_INT(name, T, lo, hi) \
static inline T slop_int_##name##_add(T a, T b) { \
    require(b > 0 ? a <= hi - b : a >= lo - b, "addition overflow"); \
    return (T)(a + b); \
} \
static inline T slop_int_##name##_sub(T a, T b) { \
    require(b > 0 ? a >= lo + b : a <= hi + b, "subtraction overflow"); \
    return (T)(a - b); \
} \
static inline T slop_int_##name##_mul(T a, T b) { \
    return (T)slop_int_mul(a, b, lo, hi); \
} \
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

#define SLOP_UNSIGNED_INT(name, T, hi) \
static inline T slop_int_##name##_add(T a, T b) { \
    require(a <= hi - b, "addition overflow"); \
    return (T)(a + b); \
} \
static inline T slop_int_##name##_sub(T a, T b) { \
    require(a >= b, "subtraction underflow"); \
    return (T)(a - b); \
} \
static inline T slop_int_##name##_mul(T a, T b) { \
    require(!b || a <= hi / b, "multiplication overflow"); \
    return (T)(a * b); \
} \
static inline T slop_int_##name##_div(T a, T b) { \
    require(b != 0, "division by zero"); \
    return (T)(a / b); \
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
