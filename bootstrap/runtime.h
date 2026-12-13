// Runtime for the trusted stage-zero source. No token recognition lives here.
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { const uint8_t *data; size_t len; } Bytes;
typedef struct { const char *kind; size_t end; } Token;

static void require(bool ok, const char *reason) {
    if (!ok) {
        fprintf(stderr, "bootstrap failure: %s\n", reason);
        exit(2);
    }
}

static size_t add(size_t a, size_t b) {
    require(a <= SIZE_MAX - b, "addition overflow");
    return a + b;
}

static size_t sub(size_t a, size_t b) {
    require(a >= b, "subtraction underflow");
    return a - b;
}

static uint8_t at(Bytes s, size_t i) {
    require(i < s.len, "index out of range");
    return s.data[i];
}

static Bytes slice(Bytes s, size_t lo, size_t hi) {
    require(lo <= hi && hi <= s.len, "slice out of range");
    return (Bytes){s.data + lo, hi - lo};
}

static bool sl_contains(Bytes s, uint8_t c) {
    return memchr(s.data, c, s.len) != NULL;
}

static bool sl_starts_with(Bytes s, size_t at, Bytes word) {
    return at <= s.len && word.len <= s.len - at &&
           memcmp(s.data + at, word.data, word.len) == 0;
}

static bool equal(Bytes a, Bytes b) {
    return a.len == b.len && sl_starts_with(a, 0, b);
}
