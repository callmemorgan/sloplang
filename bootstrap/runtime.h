// C11 primitives shared by the seed and native Slop programs.
// Linux stat can fail with EOVERFLOW on a post-2038 file before Slop has a
// chance to clamp its timestamp to usize. Set both widths before libc headers.
#if defined(__linux__) && defined(__SIZEOF_POINTER__) && __SIZEOF_POINTER__ == 4
#ifndef _FILE_OFFSET_BITS
#define _FILE_OFFSET_BITS 64
#endif
#if _FILE_OFFSET_BITS == 64 && !defined(_TIME_BITS)
#define _TIME_BITS 64
#endif
#endif

// GCC requires the threshold in the diagnostic name. Clang takes it
// from the command line. Leave unrelated warnings at their usual level.
#ifdef SLOP_CHECK_FRAMES
#ifdef __clang__
#pragma clang diagnostic error "-Wframe-larger-than"
#elif defined(__GNUC__)
#pragma GCC diagnostic error "-Wframe-larger-than=262144"
#endif
#endif

#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#if !defined(__wasi__) && !defined(SLOP_WASM_TARGET)
#include <signal.h>
static volatile sig_atomic_t slop_interrupt;
#endif

typedef struct { const uint8_t *data; size_t len; } Bytes;
typedef struct { const char *kind; size_t end; } Token;

// Set before starting workers, cleared after joining the last one. A fatal
// error must never run global cleanup while another thread is using the data.
static bool slop_workers_active;
// Only a thread in sum_chunks installs this. Wait for the preceding chunks
// before the diagnostic, then drain the output up to the failed check.
static _Thread_local void (*slop_chunk_failure)(bool reported);
// Set in a copy made by run_copies. A copy can use its own memory and read
// ordinary files. Its caller learns only whether it finished, so everything
// that could reach outside it stops it first, including error messages.
static bool slop_in_copy;
static inline void slop_parent_only(void) {
#if !defined(__wasi__) && !defined(SLOP_WASM_TARGET) && !defined(SLOP_WASM_STANDALONE) && \
    !defined(SLOP_VERIFIED_LIBRARY) && !defined(SLOP_VERIFIED_COMMAND)
    if (slop_in_copy) _Exit(2);
#endif
}
// The compiler and archived seeds run their own drivers. User programs
// select their diagnostic prefix once, before starting any workers.
static const char *slop_failure_prefix = "bootstrap failure: ";

#if defined(SLOP_WASM_STANDALONE) || defined(SLOP_VERIFIED_LIBRARY) || defined(SLOP_VERIFIED_COMMAND)
// A freestanding build has no C diagnostics. The validator must
// establish that every emitted trap is unreachable before installation.
__attribute__((always_inline))
static inline _Noreturn void slop_fail_check(const char *reason) {
    (void)reason;
    __builtin_trap();
}
#else
static _Noreturn void slop_stop(void) {
    if (!slop_workers_active) exit(2);
    if (slop_chunk_failure) slop_chunk_failure(true);
    _Exit(2);
}

#if defined(__GNUC__) || defined(__clang__)
__attribute__((cold, noinline))
#endif
static _Noreturn void slop_fail_check(const char *reason) {
    slop_parent_only();
    if (slop_chunk_failure) slop_chunk_failure(false);
    fprintf(stderr, "%s%s\n", slop_failure_prefix, reason);
    slop_stop();
}
#endif

static inline void require(bool ok, const char *reason) {
    if (!ok) slop_fail_check(reason);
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

// Check that the measure limit-i of a loop fell in this pass. It was `before`,
// so i was limit-before then. C compilers see that i rises more often than
// that the difference falls.
static inline void progress(size_t limit, size_t before, size_t i) {
#ifdef __clang__
    (void)sub(limit, i);
    require(i > limit - before, "loop measure did not decrease");
#else
    // GCC can more often tell in advance that a single comparison holds.
    if (i - (limit - before) - 1 < before) return;
    (void)sub(limit, i);
    require(false, "loop measure did not decrease");
#endif
}

static inline Bytes slice(Bytes s, size_t lo, size_t hi) {
    require(lo <= hi && hi <= s.len, "slice out of range");
#ifdef SLOP_WASM_STANDALONE
    // A checked module has no data section, so an empty slice keeps its address.
    return (Bytes){s.len ? s.data + lo : s.data, hi - lo};
#else
    return (Bytes){s.len ? s.data + lo : (const uint8_t *)"", hi - lo};
#endif
}

static inline bool sl_contains(Bytes s, uint8_t c) {
    return s.len && memchr(s.data, c, s.len) != NULL;
}

static inline bool sl_starts_with(Bytes s, size_t at, Bytes word) {
    return at <= s.len && word.len <= s.len - at &&
           (!word.len || memcmp(s.data + at, word.data, word.len) == 0);
}

static inline bool equal(Bytes a, Bytes b) {
    if (a.len != b.len) return false;
    if (!a.len) return true;
    // Empty descriptors can carry a null pointer. Keep the nonempty
    // storage invariant visible when comparing payloads inside unions.
    require(a.data && b.data, "missing byte storage");
    // Equal keys are often the same stored bytes, however long.
    if (a.data == b.data) return true;
    return memcmp(a.data, b.data, a.len) == 0;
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
static inline Bytes read_stdin_checked(size_t limit, const char *too_large) {
    slop_parent_only();
    if (limit > (size_t)PTRDIFF_MAX) limit = (size_t)PTRDIFF_MAX;
    size_t len = 0, capacity = limit < 4096 ? limit : 4096;
    uint8_t *data = malloc(capacity ? capacity : 1);
    require(data != NULL, "out of memory");
    for (;;) {
        if (len == limit) {
            if (fgetc(stdin) != EOF) {
                free(data);
                require(false, too_large);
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

static inline Bytes read_stdin(size_t limit) {
    return read_stdin_checked(limit, "input too large");
}

// Return the first invalid byte range, or the length on success. The caller
// decides whether its input is arbitrary bytes or must be well-formed UTF-8.
static inline size_t utf8_error_range(Bytes source, size_t *end) {
    for (size_t i = 0; i < source.len;) {
        // Read only complete words. memcpy permits unaligned slices.
        while (source.len - i >= 8) {
            uint64_t word;
            memcpy(&word, source.data + i, sizeof word);
            if (word & UINT64_C(0x8080808080808080)) break;
            i += 8;
        }
        if (i == source.len) break;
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

static inline void slop_check_write(bool ok, const char *reason) {
    if (ok) return;
#if !defined(__wasi__) && !defined(SLOP_WASM_TARGET) && defined(SIGPIPE)
    // A downstream reader stopped. Let pool cleanup reap the children and
    // propagate SIGPIPE. Other write failures keep their normal diagnostic.
    if (!slop_workers_active && slop_interrupt == SIGPIPE) exit(2);
#endif
    slop_fail_check(reason);
}

static inline void sl_report_error(Bytes message, size_t offset) {
    slop_parent_only();
    slop_check_write(fwrite(message.data, 1, message.len, stderr) == message.len &&
                     fprintf(stderr, " at byte %zu\n", offset) >= 0, "output error");
}

// One callback's standard output is a group. Publish it with one locked
// write, or copy it into owner-provided storage for ordered publication.
#define SLOP_OUTPUT_GROUPS 1
typedef struct SlopSnapshot {
    struct SlopSnapshot *next;
    uint8_t data[];
} SlopSnapshot;
typedef struct {
    uint8_t *data;
    size_t len, cap;
    bool active;
    SlopSnapshot *snapshots;
} SlopOutput;
static _Thread_local SlopOutput slop_out;

// A file visitor may read slices of several results until its output group
// ends. Keep each address stable without touching the caller's arena.
static inline uint8_t *slop_group_bytes(size_t n) {
    static _Thread_local uint8_t empty;
    if (!n) return &empty;
    require(n <= PTRDIFF_MAX - sizeof(SlopSnapshot), "byte allocation too large");
    SlopSnapshot *b = malloc(sizeof *b + n);
    require(b != NULL, "out of memory");
    b->next = slop_out.snapshots;
    slop_out.snapshots = b;
    return b->data;
}

static inline void slop_release_snapshots(void) {
    while (slop_out.snapshots) {
        SlopSnapshot *b = slop_out.snapshots;
        slop_out.snapshots = b->next;
        free(b);
    }
}

// Count bytes accepted by stdout, including buffered writes. Workers
// accumulate separately and publish their counts only after joining.
// Never interrupt an unrelated print on a narrow target.
typedef struct { size_t bytes; bool overflow; } SlopOutputCount;
static SlopOutputCount slop_written;

static inline void slop_account(SlopOutputCount *count, size_t n) {
    if (n > SIZE_MAX - count->bytes) count->overflow = true;
    else count->bytes += n;
}

static inline size_t sl_stdout_bytes(void) {
    require(!slop_written.overflow, "stdout count exceeds usize");
    return slop_written.bytes;
}

// A failed worker uses _Exit. Flush the caller's completed output now,
// before another thread can hold the stream lock or publish a group.
static inline void slop_begin_workers(void) {
    slop_check_write(fflush(stdout) == 0 && !ferror(stdout), "output error");
    slop_workers_active = true;
}

static inline void slop_output_begin(void) {
    require(!slop_out.active, "nested output group");
    slop_out.active = true;
}

static inline size_t slop_output_size(void) { return slop_out.len; }

static inline void slop_output_finish(void *storage) {
    if (storage) memcpy(storage, slop_out.data, slop_out.len);
    else if (slop_out.len)
        slop_check_write(fwrite(slop_out.data, 1, slop_out.len, stdout) == slop_out.len, "output error");
    slop_release_snapshots();
    slop_out.active = false;
    slop_out.len = 0;
}

static inline void slop_output_end(void) { slop_output_finish(NULL); }

static inline void slop_output_release(void) {
    slop_release_snapshots();
    free(slop_out.data);
    slop_out = (SlopOutput){0};
}

static inline void sl_print_bytes(Bytes text) {
    if (!text.len) return;
    if (!slop_out.active) {
        slop_parent_only();
        slop_check_write(fwrite(text.data, 1, text.len, stdout) == text.len, "output error");
        slop_account(&slop_written, text.len);
        return;
    }
    size_t end = add(slop_out.len, text.len);
    if (end > slop_out.cap) {
        size_t cap = slop_out.cap ? slop_out.cap : 4096;
        while (cap < end) cap = add(cap, cap);
        uint8_t *p = realloc(slop_out.data, cap);
        require(p != NULL, "out of memory");
        slop_out.cap = cap;
        slop_out.data = p;
    }
    memcpy(slop_out.data + slop_out.len, text.data, text.len);
    slop_out.len = end;
}

static inline void sl_write_byte(uint8_t c) {
    if (slop_out.active) sl_print_bytes((Bytes){&c, 1});
    else {
        slop_parent_only();
        slop_check_write(putchar(c) != EOF, "output error");
        slop_account(&slop_written, 1);
    }
}

static inline void sl_write_num(size_t n) {
    uint8_t buf[3 * sizeof(size_t)];
    size_t i = sizeof buf;
    do {
        buf[--i] = (uint8_t)('0' + n % 10);
        n /= 10;
    } while (n);
    sl_print_bytes((Bytes){buf + i, sizeof buf - i});
}

static inline void sl_print_num(size_t n) {
    sl_write_num(n);
    sl_write_byte('\n');
}

static inline void sl_print_line(Bytes text) {
    sl_print_bytes(text);
    sl_write_byte('\n');
}

// A buffered write may only fail when the program flushes its last bytes.
static inline int finish_program(size_t status) {
    slop_check_write(fflush(stdout) == 0 && !ferror(stdout), "output error");
    return (int)(status % 256u);
}

// Marked only for a direct read under the matching immutable byte range.
#ifdef SLOP_KEEP_CHECKS
#define SL_AT_PROVEN(s,i) at((s),(i))
#else
#define SL_AT_PROVEN(s,i) ((s).data[(i)])
#endif

// In a counted range, the index is strictly less than a usize endpoint.
// So is a counter that starts at 0 and goes up at most once per pass.
#ifdef SLOP_KEEP_CHECKS
#define SL_NEXT_PROVEN(a, b) add((a), (b))
#else
#define SL_NEXT_PROVEN(a, b) ((a) + (b))
#endif

// A bounded step proves the measure is defined and smaller. When only
// the direction is known, keep computing the measure to catch underflow.
#ifdef SLOP_KEEP_CHECKS
#define SL_PROGRESS_PROVEN(before, after) require((after) < (before), "loop measure did not decrease")
#define SL_RISE_PROVEN(before, after) SL_PROGRESS_PROVEN(before, after)
#else
#define SL_PROGRESS_PROVEN(before, after) ((void)(before))
#define SL_RISE_PROVEN(before, after) ((void)(before), (void)(after))
#endif

// A module can export several constructors and functions even when its
// importer only needs one of them. Keep warnings enabled for the bodies.
#if defined(__GNUC__) || defined(__clang__)
#define SL_LOCAL static inline __attribute__((unused))
#else
#define SL_LOCAL static inline
#endif

// Proved slice and division helpers used when a proof already guarantees
// the bounds or nonzero divisor. Compiling with -DSLOP_KEEP_CHECKS restores
// the runtime checks.
static inline Bytes slop_slice_proven(Bytes s, size_t lo, size_t hi) {
#ifdef SLOP_KEEP_CHECKS
    return slice(s, lo, hi);
#elif defined(SLOP_WASM_STANDALONE)
    return (Bytes){s.len ? s.data + lo : s.data, hi - lo};
#else
    return (Bytes){s.len ? s.data + lo : (const uint8_t *)"", hi - lo};
#endif
}

static inline size_t sl_div_proven(size_t a, size_t b) {
#ifdef SLOP_KEEP_CHECKS
    return sl_div(a, b);
#else
    return a / b;
#endif
}

static inline size_t sl_rem_proven(size_t a, size_t b) {
#ifdef SLOP_KEEP_CHECKS
    return sl_rem(a, b);
#else
    return a % b;
#endif
}
