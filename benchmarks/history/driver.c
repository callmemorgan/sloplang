// Read every result in the audit build, then run the same sums without
// row tracing or allocator wrappers in the timing build.
#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <time.h>

static void checkpoint(size_t);
#ifdef AUDIT
static void observe(size_t);
#define OBSERVE(n) observe(n)
#else
#define OBSERVE(n) ((void)0)
#endif
#define main slop_example_main
#include "versions.c"
#undef main

_Static_assert(sizeof(size_t) == 8, "requires 64-bit size_t");
static size_t n, branches;
static int filter;
static size_t stage, bytes[7], initial_peak;
// The linker redirects allocator calls after compilation. Do not let
// the compiler retain the old counts across a call to a builtin.
static volatile size_t peak, live, allocations, frees, resizes;
static uint64_t times[7];

static void checkpoint(size_t index) {
    if (index != stage++ || index >= 7) abort();
    struct timespec stamp;
    if (clock_gettime(CLOCK_MONOTONIC, &stamp)) abort();
    times[index] = (uint64_t)stamp.tv_sec * 1000000000 + stamp.tv_nsec;
    bytes[index] = live;
    if (index == 1) {
        initial_peak = peak;
        peak = live;
    }
}

static const size_t codes[] = {400, 404, 499, 500, 503, 599, 600, 429};
static size_t code(size_t i) { return codes[(i * 37 + i / 13) % 8]; }
static size_t duration(size_t i) { return 1 + i * 19 % 1000; }
static size_t edited_key(size_t branch) { return (branch * 997 + 17) % n; }

static size_t expected(void) {
    size_t base = 0, selected = 0;
    for (size_t i = 0; i < n; ++i) {
        base += duration(i);
        if (code(i) >= 500 && code(i) < 600) selected += duration(i);
    }
    size_t result = base, last = 0;
    for (size_t i = 0; i < branches; ++i) {
        last = filter ? selected : base - duration(edited_key(i)) + 10000 + i;
        result += last;
    }
    return result + last;
}

#ifdef AUDIT
// Each direct allocation gets an aligned size prefix. The counters cover
// requested live bytes, including unused vector capacity. Exclude prefixes,
// allocator internals and any transient relocation inside realloc.
typedef union { size_t size; max_align_t align; } Prefix;
void *__real_realloc(void *, size_t);
void __real_free(void *);

void *__wrap_realloc(void *p, size_t nbytes) {
    if (!nbytes || nbytes > SIZE_MAX - sizeof(Prefix)) abort();
    Prefix *old = p ? (Prefix *)p - 1 : NULL;
    if (old) {
        if (live < old->size) abort();
        live -= old->size;
        ++resizes;
    } else ++allocations;
    Prefix *block = __real_realloc(old, sizeof(Prefix) + nbytes);
    if (!block) abort();
    block->size = nbytes;
    live += nbytes;
    if (live > peak) peak = live;
    return block + 1;
}

void *__wrap_malloc(size_t size) { return __wrap_realloc(NULL, size); }
void *__wrap_calloc(size_t count, size_t size) {
    if (!count || size > SIZE_MAX / count) abort();
    return memset(__wrap_malloc(count * size), 0, count * size);
}

void __wrap_free(void *p) {
    if (!p) return;
    Prefix *block = (Prefix *)p - 1;
    if (live < block->size) abort();
    live -= block->size;
    ++frees;
    __real_free(block);
}

static size_t scan, field, row, observed;
static void observe(size_t value) {
    if (scan >= branches + 2 || stage != (scan <= branches ? 3 : 5)) abort();
    size_t branch = scan > branches ? branches - 1 : scan ? scan - 1 : 0;
    if (!field && filter && scan) {
        while (row < n && (code(row) < 500 || code(row) >= 600)) ++row;
    }
    if (value == SIZE_MAX) {
        if (field || row != n) abort();
        row = 0;
        ++scan;
        return;
    }
    if (row >= n) abort();
    int edited = scan && !filter && row == edited_key(branch);
    size_t status = edited ? 503 : code(row);
    size_t ms = edited ? 10000 + branch : duration(row);
    if (value != (field == 0 ? row : field == 1 ? status : ms)) abort();
    if (++field == 3) {
        field = 0;
        ++observed;
        ++row;
    }
}
#endif

int main(int argc, char **argv) {
    if (argc != 5) return 2;
    n = strtoul(argv[1], NULL, 10);
    branches = strtoul(argv[2], NULL, 10);
    filter = atoi(argv[3]);
    if (!n || n > 1048576 || !branches || branches > 256 || n * branches > 8388608) return 2;
    size_t (*run)(size_t, size_t, bool) =
        !strcmp(argv[4], "copies") ? sl_0_copies :
        !strcmp(argv[4], "replay") ? sl_0_replay :
        !strcmp(argv[4], "borrowed") ? sl_0_borrowed :
        !strcmp(argv[4], "shared") ? sl_0_shared : NULL;
    if (!run) return 2;
    size_t target = expected();
    checkpoint(0);
    size_t sum = run(n, branches, filter);
    checkpoint(6);
    if (sum != target || stage != 7 || live || allocations != frees) abort();
    printf("%zu ", sum);
#ifdef AUDIT
    if (scan != branches + 2 || !allocations || !bytes[1] || !bytes[4]) abort();
    if (bytes[2] != bytes[3] || bytes[4] != bytes[5]) abort();
    if (run == sl_0_copies && !filter) {
        size_t cap = 16;
        while (cap < n) cap *= 2;
        if (bytes[2] - bytes[4] != branches * cap * sizeof(ty_0G0)) abort();
    }
    printf("%zu %zu %zu %zu %zu %zu %zu %zu %zu %zu\n",
           observed, allocations, resizes, frees, initial_peak, peak, bytes[1],
           bytes[2], bytes[4], live);
#else
    for (size_t i = 1; i <= 6; ++i)
        printf("%llu%c", (unsigned long long)(times[i] - times[i - 1]), i == 6 ? '\n' : ' ');
#endif
    return 0;
}
