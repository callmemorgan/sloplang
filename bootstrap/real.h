#ifndef SLOP_REAL_H
#define SLOP_REAL_H

// By default GCC computes in 80-bit registers on 32-bit x86, so a result
// rounds twice and can differ from the same expression stored in memory.
#if defined(__i386__) && defined(__GNUC__) && !defined(__clang__) && __FLT_EVAL_METHOD__ == 2
#pragma GCC target("sse2,fpmath=sse")
#endif

// A multiply and an add round separately. Apple Clang can otherwise
// contract them on ARM64 in some builds but not in instrumented ones.
#if defined(__APPLE__) && defined(__aarch64__) && defined(__clang__)
#pragma clang fp contract(off)
#endif

// Ordinary Slop programs use the startup C locale and round-to-nearest.
#include <float.h>
#include <math.h>

_Static_assert(FLT_RADIX == 2 && DBL_MANT_DIG == 53 && DBL_MIN_EXP == -1021 &&
               DBL_MAX_EXP == 1024 && sizeof(double) == sizeof(uint64_t),
               "Slop f64 requires binary64 doubles");

static inline double sl_real(size_t n) { return (double)n; }
static inline bool sl_real_finite(double x) { return isfinite(x); }
static inline double sl_real_trunc(double x) { return trunc(x); }
static inline double sl_real_pow(double x, double y) { return pow(x, y); }

static inline bool sl_real_fits(double x) {
    // Compare to an exact power of two. (double)SIZE_MAX rounds up on 64-bit.
    return isfinite(x) && x >= 0.0 && x < 2.0 * (double)(SIZE_MAX / 2 + 1);
}

static inline size_t sl_real_uint(double x) {
    require(sl_real_fits(x), "real conversion out of range");
    return (size_t)x;
}

static inline double slop_real_div(double x, double y) {
    require(y != 0.0, "division by zero");
    return x / y;
}

static inline double sl_real_rem(double x, double y) {
    require(y != 0.0, "remainder by zero");
    return fmod(x, y);
}

static inline uint64_t slop_real_pattern(double x) {
    uint64_t bits;
    memcpy(&bits, &x, sizeof bits);
    return bits;
}

static inline size_t sl_real_lo(double x) { return (uint32_t)slop_real_pattern(x); }
static inline size_t sl_real_hi(double x) { return (size_t)(slop_real_pattern(x) >> 32); }

static inline double sl_real_bits(size_t low, size_t high) {
#if SIZE_MAX > UINT32_MAX
    require(low <= UINT32_MAX && high <= UINT32_MAX, "real word exceeds 32 bits");
#endif
    uint64_t bits = ((uint64_t)high << 32) | low;
    double x;
    memcpy(&x, &bits, sizeof x);
    return x;
}

static inline bool slop_real_space(uint8_t c) {
    return c == ' ' || (c >= '\t' && c <= '\r');
}

static inline size_t slop_real_digits(Bytes s, size_t i) {
    while (i < s.len && s.data[i] >= '0' && s.data[i] <= '9') ++i;
    return i;
}

static inline size_t sl_real_end(Bytes s) {
    size_t i = 0;
    while (i < s.len && slop_real_space(s.data[i])) ++i;
    if (i < s.len && (s.data[i] == '+' || s.data[i] == '-')) ++i;
    size_t start = i;
    i = slop_real_digits(s, i);
    bool has_digits = i != start;
    if (i < s.len && s.data[i] == '.') {
        start = ++i;
        i = slop_real_digits(s, i);
        has_digits = has_digits || i != start;
    }
    if (!has_digits) return 0;
    if (i < s.len && (s.data[i] == 'e' || s.data[i] == 'E')) {
        size_t exponent = i + 1;
        if (exponent < s.len && (s.data[exponent] == '+' || s.data[exponent] == '-')) ++exponent;
        size_t end = slop_real_digits(s, exponent);
        if (end > exponent) return end;
    }
    return i;
}

static inline double sl_parse_real(Bytes s) {
#if FLT_EVAL_METHOD == 0 || FLT_EVAL_METHOD == 1
    // A short fixed-point number needs at most one rounded operation.
    // The numerator and power of ten are both below 2^53. Leave longer
    // decimals, exponents, prefix scans and wider evaluation to strtod.
    if (s.len && s.len <= 17) {
        bool sign = s.data[0] == '-', point = false;
        size_t i = sign || s.data[0] == '+', digits = 0;
        uint64_t n = 0, scale = 1;
        for (; i < s.len; ++i) {
            if (!point && s.data[i] == '.') {
                point = true;
                continue;
            }
            unsigned d = (unsigned)s.data[i] - '0';
            if (d > 9 || ++digits > 15) break;
            n = n * 10 + d;
            if (point) scale *= 10;
        }
        if (i == s.len && digits) {
            double value = (double)n / (double)scale;
            return sign ? -value : value;
        }
    }
#endif
    size_t end = sl_real_end(s);
    if (!end) return 0.0;
    char text[832];
    if (end < sizeof text) {
        // Copy just the recognized prefix. strtod also accepts hex, inf and nan.
        memcpy(text, s.data, end);
        text[end] = 0;
        return strtod(text, NULL);
    }

    // Every binary64 rounding midpoint is an integer or a multiple of
    // 2^-1075 with at most 54 bits in its odd significand. Multiplying by
    // 5^1075 gives at most 768 significant decimal digits. Keeping 800 and
    // a sticky nonzero digit preserves the side of every rounding boundary.
    size_t i = 0, n = 0, kept = 0, left = 0, right = 0;
    while (i < end && slop_real_space(s.data[i])) ++i;
    bool negative = s.data[i] == '-';
    if (negative || s.data[i] == '+') ++i;
    if (negative) text[n++] = '-';
    bool fraction = false, sticky = false;
    for (; i < end && s.data[i] != 'e' && s.data[i] != 'E'; ++i) {
        uint8_t c = s.data[i];
        if (c == '.') {
            fraction = true;
            continue;
        }
        if (!fraction) ++left;
        if (!kept && c == '0') ++right;
        else if (kept < 800) {
            text[n++] = (char)c;
            ++kept;
        } else if (c != '0') sticky = true;
    }
    if (!kept) return negative ? -0.0 : 0.0;
    if (sticky) text[n++] = '1';
    right += kept + sticky;

    // Value = signed digits * 10^(left-right). Keep offsets unsigned until
    // cancellation, so a large exponent can offset thousands of zeros.
    if (i < end) {
        ++i;
        bool minus = s.data[i] == '-';
        if (minus || s.data[i] == '+') ++i;
        size_t e = 0;
        for (; i < end; ++i) {
            size_t d = s.data[i] - '0';
            if (e > (SIZE_MAX - d) / 10) {
                e = SIZE_MAX;
                break;
            }
            e = 10 * e + d;
        }
        size_t *side = minus ? &right : &left;
        *side = e > SIZE_MAX - *side ? SIZE_MAX : *side + e;
    }
    size_t magnitude = left >= right ? left - right : right - left;
    if (magnitude > 2000) {
        double result = left > right ? INFINITY : 0.0;
        return negative ? -result : result;
    }
    int scale = (int)magnitude;
    int size = snprintf(text + n, sizeof text - n, "e%d", left < right ? -scale : scale);
    require(size > 0 && (size_t)size < sizeof text - n, "real exponent too long");
    return strtod(text, NULL);
}

static inline Bytes slop_real_special(double x, bool upper) {
    const char *text = isnan(x) ? (upper ? "NAN" : "nan")
                     : signbit(x) ? (upper ? "-INF" : "-inf") : (upper ? "INF" : "inf");
    return (Bytes){(const uint8_t *)text, strlen(text)};
}

static inline Bytes sl_real_format(double x, Bytes mode, size_t precision) {
    require(mode.len == 1 && memchr("fFeEgG", mode.data[0], 6), "invalid real format");
    require(precision <= 1024, "real precision exceeds 1024");
    if (!isfinite(x)) return slop_real_special(x, mode.data[0] <= 'Z');
    char fmt[] = "%.*g";
    fmt[3] = (char)mode.data[0];
    char text[DBL_MAX_10_EXP + 1024 + 32];
    int n = snprintf(text, sizeof text, fmt, (int)precision, x);
    require(n >= 0 && (size_t)n < sizeof text, "real formatting failed");
    return slop_copy_bytes((const uint8_t *)text, (size_t)n);
}

// Try the closest decimal with p significant digits. At a power of two
// the upper half-interval can be wider. Also try the next decimal up if
// the nearest one fell below the lower rounding boundary.
static inline bool slop_real_candidate(double x, int p, char *digits, int *exponent) {
    char text[32];
    int n = snprintf(text, sizeof text, "%.*e", p - 1, x);
    require(n > p && (size_t)n < sizeof text, "real formatting failed");
    double y = strtod(text, NULL);
    if (y != x && !(y < x && !(slop_real_pattern(x) & UINT64_C(0xfffffffffffff))))
        return false;
    digits[0] = text[0];
    if (p > 1) memcpy(digits + 1, text + 2, (size_t)p - 1);
    digits[p] = 0;
    *exponent = (int)strtol(text + p + (p > 1) + 1, NULL, 10);
    if (y == x) return true;
    int j = p;
    while (j && digits[j - 1] == '9') digits[--j] = '0';
    if (j) ++digits[j - 1];
    else {
        digits[0] = '1';
        ++*exponent;
    }
    n = snprintf(text, sizeof text, "%se%d", digits, *exponent + 1 - p);
    require(n > 0 && (size_t)n < sizeof text, "real formatting failed");
    return strtod(text, NULL) == x;
}

// Two 64-bit limbs. The portable path uses four ordinary 32-bit products.
typedef struct { uint64_t hi, lo; } SlopWide;

static inline SlopWide slop_product(uint64_t a, uint64_t b) {
#if defined(__SIZEOF_INT128__) && !defined(SLOP_SOFT_PRODUCT)
    __uint128_t p = (__uint128_t)a * b;
    return (SlopWide){(uint64_t)(p >> 64), (uint64_t)p};
#else
    uint64_t al = (uint32_t)a, ah = a >> 32, bl = (uint32_t)b, bh = b >> 32;
    uint64_t low = al * bl;
    uint64_t mid = ah * bl + (low >> 32);
    uint64_t rest = al * bh + (uint32_t)mid;
    return (SlopWide){ah * bh + (mid >> 32) + (rest >> 32),
                      (rest << 32) | (uint32_t)low};
#endif
}

// Each row is floor(5^(24*i) * 2^shift), normalized to 128 bits, i=-13..13.
// Split a decimal exponent into a multiple of 24 and an exact small power.
static inline SlopWide slop_decimal_factor(int e, int q) {
    static const uint64_t small[] = {
        UINT64_C(1), UINT64_C(5), UINT64_C(25), UINT64_C(125),
        UINT64_C(625), UINT64_C(3125), UINT64_C(15625), UINT64_C(78125),
        UINT64_C(390625), UINT64_C(1953125), UINT64_C(9765625), UINT64_C(48828125),
        UINT64_C(244140625), UINT64_C(1220703125), UINT64_C(6103515625), UINT64_C(30517578125),
        UINT64_C(152587890625), UINT64_C(762939453125), UINT64_C(3814697265625), UINT64_C(19073486328125),
        UINT64_C(95367431640625), UINT64_C(476837158203125), UINT64_C(2384185791015625), UINT64_C(11920928955078125),
        UINT64_C(59604644775390625), UINT64_C(298023223876953125), UINT64_C(1490116119384765625), UINT64_C(7450580596923828125),
    };
    static const struct { uint64_t hi, lo; int shift; } powers[] = {
        {UINT64_C(0xbc807527ed3e12bc), UINT64_C(0xc605083704f5ecf2),  852},
        {UINT64_C(0x9becce62836ac577), UINT64_C(0x4ee367f9430aec32),  796},
        {UINT64_C(0x80fa687f881c7f8e), UINT64_C(0x7ce66634bc9d0b99),  740},
        {UINT64_C(0xd5605fcdcf32e1d6), UINT64_C(0xfb1e4a9a90880a64),  685},
        {UINT64_C(0xb080392cc4349dec), UINT64_C(0xbd8d794d96aacfb3),  629},
        {UINT64_C(0x91ff83775423cc06), UINT64_C(0x7b6306a34627ddcf),  573},
        {UINT64_C(0xf18899b1bc3f8ca1), UINT64_C(0xdc44e6c3cb279ac1),  518},
        {UINT64_C(0xc7caba6e7c5382c8), UINT64_C(0xfe64a52ee96b8fc0),  462},
        {UINT64_C(0xa54394fe1eedb8fe), UINT64_C(0xc2974eb4ee658828),  406},
        {UINT64_C(0x88b402f7fd75539b), UINT64_C(0x11dbcb0218ebb414),  350},
        {UINT64_C(0xe2280b6c20dd5232), UINT64_C(0x25c6da63c38de1b0),  295},
        {UINT64_C(0xbb127c53b17ec159), UINT64_C(0x5560c018580d5d52),  239},
        {UINT64_C(0x9abe14cd44753b52), UINT64_C(0xc4926a9672793542),  183},
        {UINT64_C(0x8000000000000000), UINT64_C(0x0000000000000000),  127},
        {UINT64_C(0xd3c21bcecceda100), UINT64_C(0x0000000000000000),   72},
        {UINT64_C(0xaf298d050e4395d6), UINT64_C(0x9670b12b7f410000),   16},
        {UINT64_C(0x90e40fbeea1d3a4a), UINT64_C(0xbc8955e946fe31cd),  -40},
        {UINT64_C(0xefb3ab16c59b14a2), UINT64_C(0xc5cfe94ef3ea101e),  -95},
        {UINT64_C(0xc646d63501a1511d), UINT64_C(0xb281e1fd541501b8), -151},
        {UINT64_C(0xa402b9c5a8d3a6e7), UINT64_C(0x5f16206c9c6209a6), -207},
        {UINT64_C(0x87aa9aff79042286), UINT64_C(0x90fb44d2f05d0842), -263},
        {UINT64_C(0xe070f78d3927556a), UINT64_C(0x85bbe253f47b1417), -318},
        {UINT64_C(0xb9a74a0637ce2ee1), UINT64_C(0x6d953e2bd7173692), -374},
        {UINT64_C(0x9991a6f3d6bf1765), UINT64_C(0xacca6da1e0a8ef29), -430},
        {UINT64_C(0xfe0efb53d30dd4d7), UINT64_C(0xed238cd383aa0110), -485},
        {UINT64_C(0xd226fc195c6a2f8c), UINT64_C(0x73832eec6fff3111), -541},
        {UINT64_C(0xadd57a27d29339f6), UINT64_C(0x79c5db9af1f9b563), -597},
    };
    // The factor is 5^q * 2^(e+q+121). Near one, it fits in the high limb.
    int bits = e + q + 121;
    if (q >= 0 && bits >= 64) return (SlopWide){small[q] << (bits - 64), 0};
    int row = (q + 13 * 24) / 24;
    uint64_t f = small[(q + 13 * 24) % 24];
    SlopWide low = slop_product(powers[row].lo, f);
    SlopWide high = slop_product(powers[row].hi, f);
    uint64_t middle = high.lo + low.hi;
    high.hi += middle < low.hi;
    int shift = powers[row].shift - bits; // 0..57
    if (!shift) return (SlopWide){middle, low.lo};
    return (SlopWide){(high.hi << (64 - shift)) | (middle >> shift),
                      (middle << (64 - shift)) | (low.lo >> shift)};
}

// Multiply n by the factor and shift down by 123 bits. Return the whole
// part and the first 59 bits of the fraction.
static inline SlopWide slop_scaled(uint64_t n, SlopWide factor) {
    SlopWide high = slop_product(n, factor.hi);
    uint64_t middle = high.lo + slop_product(n, factor.lo).hi;
    high.hi += middle < high.lo;
    return (SlopWide){(high.hi << 5) | (middle >> 59), middle & ((UINT64_C(1) << 59) - 1)};
}

// floor(log10(2^e)) - 1, exact over the binary64 exponent range.
// test_real_format.py checks both this approximation and every table scale.
static inline int slop_decimal_grid(int e) {
    return (e * 78913 + (1 << 27)) / (1 << 18) - 513;
}

// Given a positive finite x, find a shortest decimal coefficient * 10^power.
static inline bool slop_decimal_interval(double x, uint64_t *coefficient, int *power) {
    uint64_t bits = slop_real_pattern(x);
    int field = (int)(bits >> 52);
    uint64_t fraction = bits & UINT64_C(0xfffffffffffff);
    uint64_t m = field ? (UINT64_C(1) << 52) + fraction : fraction;
    int e = field ? field - 1075 : -1074;

    // x = m * 2^e. Choose a decimal unit 10^k ten to one hundred times
    // finer than the binary spacing. For n quarter-ulps the scaled
    // value is n * 2^(e-2) * 10^-k ~= n * factor / 2^123.
    int k = slop_decimal_grid(e);
    SlopWide factor = slop_decimal_factor(e, -k);
    // Quarter-ulp coordinates handle the narrower lower gap at powers of two.
    SlopWide lower = slop_scaled(4 * m - (field > 1 && !fraction ? 1 : 2), factor);
    SlopWide center = slop_scaled(4 * m, factor);
    SlopWide upper = slop_scaled(4 * m + 2, factor);

    // Each factor rounds down by less than 3 units: less than 2 from the
    // normalized table and less than 1 from the final shift. Multiplication
    // by n < 2^55 can change the retained fraction by at most one unit.
    // Defer uncertain integer boundaries and half ties to the slow path.
    const uint64_t half = UINT64_C(1) << 58;
    const uint64_t mask = 2 * half - 1;
    if (k > 0 || e - k + 121 < 64) {
        if (!lower.lo || lower.lo == mask || !upper.lo || upper.lo == mask ||
            !center.lo || center.lo == mask || center.lo == half || center.lo == half - 1)
            return false;
    }
    bool even = !(m & 1);
    uint64_t lo = lower.hi + (lower.lo != 0 || !even);
    uint64_t hi = upper.hi - (upper.lo == 0 && !even);
    uint64_t c = center.hi;
    bool tail = center.lo != 0;
    int round = (center.lo > half) - (center.lo < half);
    // Coarsen the decimal grid while any point still rounds to this float.
    for (;;) {
        uint64_t first = (lo + 9) / 10, last = hi / 10;
        if (first > last) break;
        lo = first;
        hi = last;
        uint64_t r = c % 10;
        round = r == 5 ? (int)tail : (int)r - 5;
        tail = tail || r != 0;
        c /= 10;
        ++k;
    }
    c += round > 0 || (!round && (c & 1));
    *coefficient = c < lo ? lo : c > hi ? hi : c;
    *power = k;
    return true;
}

static inline int slop_u64_digits(uint64_t x, char *digits) {
    char text[20];
    size_t i = sizeof text;
    do {
        text[--i] = (char)('0' + x % 10);
        x /= 10;
    } while (x);
    memcpy(digits, text + i, sizeof text - i);
    return (int)(sizeof text - i);
}

static inline Bytes sl_real_text(double x) {
    if (!isfinite(x)) return slop_real_special(x, false);
    bool negative = signbit(x);
    if (negative) x = -x;
    char digits[20], text[32];
    int count, exponent;
    uint64_t coefficient;
    int power;
    if (x < 0x1p53 && (double)(uint64_t)x == x) {
        count = slop_u64_digits((uint64_t)x, digits);
        exponent = count - 1;
    } else if (slop_decimal_interval(x, &coefficient, &power)) {
        count = slop_u64_digits(coefficient, digits);
        exponent = power + count - 1;
    } else {
        // Every decimal grid is contained in the next one. A binary64
        // always round-trips at 17 significant digits.
        int lo = 1, hi = 17;
        while (lo < hi) {
            int p = (lo + hi) / 2;
            if (slop_real_candidate(x, p, digits, &exponent)) hi = p;
            else lo = p + 1;
        }
        require(slop_real_candidate(x, lo, digits, &exponent), "real did not round-trip");
        count = lo;
    }
    while (count > 1 && digits[count - 1] == '0') --count;
    int abs_exp = exponent < 0 ? -exponent : exponent;
    int len = 2 + (exponent < 0) + (abs_exp > 9) + (abs_exp > 99);
    int point = exponent + 1;
    int fixed = point <= 0 ? count + 2 - point : point < count ? count + 1 : point;
    bool scientific = count + (count > 1) + len < fixed;
    if (scientific) point = 1;
    int n = 0;
    if (negative) text[n++] = '-';
    if (point <= 0) {
        text[n++] = '0';
        text[n++] = '.';
        for (int i = 0; i < -point; ++i) text[n++] = '0';
    }
    for (int i = 0; i < count; ++i) {
        if (i && i == point) text[n++] = '.';
        text[n++] = digits[i];
    }
    for (int i = count; i < point; ++i) text[n++] = '0';
    if (scientific) {
        text[n++] = 'e';
        if (exponent < 0) text[n++] = '-';
        n += slop_u64_digits((uint64_t)abs_exp, text + n);
    }
    return slop_copy_bytes((const uint8_t *)text, (size_t)n);
}

#endif
