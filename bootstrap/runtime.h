// C11 primitives shared by the seed and native Slop programs.
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { const uint8_t *data; size_t len; } Bytes;
typedef struct { const char *kind; size_t end; } Token;

static inline void require(bool ok, const char *reason) {
    if (!ok) {
        fprintf(stderr, "bootstrap failure: %s\n", reason);
        exit(2);
    }
}

static inline size_t add(size_t a, size_t b) {
    require(a <= SIZE_MAX - b, "addition overflow");
    return a + b;
}

static inline size_t sub(size_t a, size_t b) {
    require(a >= b, "subtraction underflow");
    return a - b;
}

static inline uint8_t at(Bytes s, size_t i) {
    require(i < s.len, "index out of range");
    return s.data[i];
}

static inline Bytes slice(Bytes s, size_t lo, size_t hi) {
    require(lo <= hi && hi <= s.len, "slice out of range");
    return (Bytes){s.data + lo, hi - lo};
}

static inline bool sl_contains(Bytes s, uint8_t c) {
    return memchr(s.data, c, s.len) != NULL;
}

static inline bool sl_starts_with(Bytes s, size_t at, Bytes word) {
    return at <= s.len && word.len <= s.len - at &&
           memcmp(s.data + at, word.data, word.len) == 0;
}

static inline bool equal(Bytes a, Bytes b) {
    return a.len == b.len && sl_starts_with(a, 0, b);
}

static inline size_t sl_widen(uint8_t n) {
    return n;
}

static inline size_t sl_mul(size_t a, size_t b) {
    require(!b || a <= SIZE_MAX / b, "multiplication overflow");
    return a * b;
}

static inline size_t sl_div(size_t a, size_t b) {
    require(b != 0, "division by zero");
    return a / b;
}

static inline size_t sl_rem(size_t a, size_t b) {
    require(b != 0, "remainder by zero");
    return a % b;
}

static inline void sl_print_num(size_t n) {
    require(printf("%zu\n", n) >= 0, "output error");
}

static inline void sl_print_line(Bytes text) {
    require(fwrite(text.data, 1, text.len, stdout) == text.len && putchar('\n') != EOF,
            "output error");
}
