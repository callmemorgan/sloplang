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

// The buffer always has a valid base, including for empty input. At the
// limit, read one byte to distinguish an exact fit from a truncated stream.
static inline Bytes read_stdin(size_t limit) {
    size_t len = 0, capacity = limit < 4096 ? limit : 4096;
    uint8_t *data = malloc(capacity ? capacity : 1);
    require(data != NULL, "out of memory");
    for (;;) {
        if (len == limit) {
            if (fgetc(stdin) != EOF) {
                free(data);
                require(false, "input too large");
            }
            break;
        }
        if (len == capacity) {
            capacity = capacity > limit / 2 ? limit : capacity * 2;
            uint8_t *larger = realloc(data, capacity);
            if (!larger) free(data);
            require(larger != NULL, "out of memory");
            data = larger;
        }
        size_t n = fread(data + len, 1, capacity - len, stdin);
        if (!n) break;
        len += n;
    }
    if (ferror(stdin)) {
        free(data);
        require(false, "input error");
    }
    return (Bytes){data, len};
}

// Return the first invalid byte range, or the length on success. The caller
// decides whether its input is arbitrary bytes or must be well-formed UTF-8.
static inline size_t utf8_error_range(Bytes source, size_t *end) {
    for (size_t i = 0; i < source.len;) {
        size_t start = i;
        uint8_t lead = source.data[i++];
        if (lead < 0x80) continue;
        if (lead < 0xc2 || lead > 0xf4) {
            *end = i;
            return start;
        }
        unsigned count = lead < 0xe0 ? 1 : lead < 0xf0 ? 2 : 3;
        // Exclude overlong forms, surrogate code points and values above U+10FFFF.
        uint8_t lo = lead == 0xe0 ? 0xa0 : lead == 0xf0 ? 0x90 : 0x80;
        uint8_t hi = lead == 0xed ? 0x9f : lead == 0xf4 ? 0x8f : 0xbf;
        for (unsigned j = 0; j < count; ++j) {
            if (i == source.len || source.data[i] < lo || source.data[i] > hi) {
                *end = i;
                return start;
            }
            ++i;
            lo = 0x80;
            hi = 0xbf;
        }
    }
    *end = source.len;
    return source.len;
}

static inline size_t sl_utf8_error(Bytes source) {
    size_t end;
    return utf8_error_range(source, &end);
}

static inline void sl_report_error(Bytes message, size_t offset) {
    require(fwrite(message.data, 1, message.len, stderr) == message.len &&
            fprintf(stderr, " at byte %zu\n", offset) >= 0, "output error");
}

static inline void sl_print_bytes(Bytes text) {
    require(fwrite(text.data, 1, text.len, stdout) == text.len, "output error");
}

static inline void sl_print_num(size_t n) {
    require(printf("%zu\n", n) >= 0, "output error");
}

static inline void sl_print_line(Bytes text) {
    sl_print_bytes(text);
    require(putchar('\n') != EOF, "output error");
}

// A buffered write may only fail when the program flushes its last bytes.
static inline int finish_program(size_t status) {
    require(fflush(stdout) == 0 && !ferror(stdout), "output error");
    return (int)(status % 256u);
}
