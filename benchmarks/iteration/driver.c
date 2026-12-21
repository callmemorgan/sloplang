// One decoded batch for every implementation. The driver allocates the
// input before measurement and keeps it alive until the last call returns.
#define _GNU_SOURCE
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#ifdef EXTERNAL
typedef struct { uint32_t f_status; size_t f_ms; } Request;
extern int reduce(const Request *, size_t, size_t, size_t *);
#else
#define main slop_example_main
#include "report.c"
#undef main
typedef ty_0_Request Request;

static SlopVec borrow(Request *data, size_t n) {
    return (SlopVec){.data = data, .len = n, .cap = n};
}

#ifndef OUTPUTS
__attribute__((noinline))
static int reduce(Request *data, size_t n, size_t seed, size_t *out) {
#ifdef CAPTURE_MINIMUM
    SUM_TYPE result = KERNEL(borrow(data, n), data[0].f_ms / 2, seed);
#else
    SUM_TYPE result = KERNEL(borrow(data, n), seed);
#endif
    if (result.tag == 1) { *out = result.data.p_Ok; return 0; }
    if (result.tag != 2) abort();
    *out = result.data.p_Err.f_row;
    return 1;
}
#endif
#endif

_Static_assert(sizeof(Request) == 16 && offsetof(Request, f_ms) == 8, "requires 64-bit layout");

// Observe allocator calls linked from the executable. This excludes
// allocations inside dynamic libraries, including any thread setup.
static volatile int observing;
static volatile size_t allocations, resizes, releases, largest, growth_live;
void *__real_malloc(size_t);
void *__real_calloc(size_t, size_t);
void *__real_realloc(void *, size_t);
void __real_free(void *);

static void request(int resize, size_t n) {
    if (observing) {
        // The only resizable allocation in the output test is a full
        // vector. Count live bytes exposed to growth, not physical copies.
        if (resize) {
            ++resizes;
            growth_live += largest;
        }
        else ++allocations;
        if (n > largest) largest = n;
    }
}

void *__wrap_malloc(size_t n) {
    request(0, n);
    return __real_malloc(n);
}
void *__wrap_calloc(size_t n, size_t width) {
    request(0, n * width);
    return __real_calloc(n, width);
}
void *__wrap_realloc(void *p, size_t n) {
    request(p != NULL, n);
    return __real_realloc(p, n);
}
void __wrap_free(void *p) {
    if (observing && p) ++releases;
    __real_free(p);
}

#ifndef OUTPUTS
static uint64_t nanos(void) {
    struct timespec stamp;
    if (clock_gettime(CLOCK_MONOTONIC, &stamp)) abort();
    return (uint64_t)stamp.tv_sec * 1000000000 + stamp.tv_nsec;
}
#else
static void check_output(Request *data, size_t n, SlopVec actual, size_t hits) {
    if (actual.len != hits) abort();
    size_t index = 0;
    for (size_t i = 0; i < n; ++i) {
        if (data[i].f_status / 100 == 5 &&
            SL_VEC_AT(size_t, actual, index++) != data[i].f_ms) abort();
    }
}
#endif

typedef struct { size_t hits, last, sum; } Expected;

static Expected fill(Request *data, size_t n, uint32_t *state) {
    Expected result = {0};
    for (size_t i = 0; i < n; ++i) {
        *state = 1664525u * *state + 1013904223u;
        data[i] = (Request){(*state >> 16) % 700, 1 + *state % 1000};
        if (data[i].f_status / 100 == 5
#ifdef CAPTURE_MINIMUM
            && data[i].f_ms >= data[0].f_ms / 2
#endif
        ) {
            result.sum += data[i].f_ms;
            ++result.hits;
            result.last = i;
        }
    }
    if (result.hits < 2) abort();
    return result;
}

int main(int argc, char **argv) {
    if (argc != 5) return 2;
    size_t n = strtoul(argv[1], NULL, 10);
    size_t batches = strtoul(argv[2], NULL, 10);
    int mode = atoi(argv[3]);
    if (!n || n > 1048576 || !batches || batches > 65536) return 2;
    Request *data = malloc(n * sizeof *data);
    if (!data) abort();
    uint32_t state = 42;
    int repeat = atoi(argv[4]);
    size_t expected = 0, hits = 0, failure = 0;
    // Compute the expected total and final selected index independently
    // before choosing the initial accumulator for the overflow case.
    for (size_t batch = 0; batch < batches; ++batch) {
        if (repeat) state = 42;
        Expected ref = fill(data, n, &state);
        hits += ref.hits;
        expected += ref.sum;
        failure = batch * n + ref.last;
    }
    uint64_t elapsed = 0;
    size_t consumed = n * batches;
#ifdef OUTPUTS
    if (batches != 1) abort();
    if (mode == 1) data[failure].f_ms = SIZE_MAX;
    observing = 1;
    if (mode == 2) {
        SlopVec output = sl_0_durations(borrow(data, n));
        check_output(data, n, output, hits);
        slop_vec_drop(&output);
    } else {
        REPORT_TYPE result = sl_0_report(borrow(data, n));
        if (mode) {
            if (result.tag != 2 || result.data.p_Err.f_row != failure) abort();
            consumed = failure + 1;
        } else {
            if (result.tag != 1 || result.data.p_Ok.f_total != expected) abort();
            check_output(data, n, result.data.p_Ok.f_values, hits);
            slop_vec_drop(&result.data.p_Ok.f_values);
        }
    }
    observing = 0;
    if (allocations != 1 || releases != 1) abort();
#else
    size_t value;
    state = 42;
    Expected warm = fill(data, n, &state);
    if (reduce(data, n, 0, &value) || value != warm.sum) abort();
    // A seed one above the largest safe seed must fail on the last
    // selected row of the last batch. Every selected duration is positive.
    size_t reference = mode ? SIZE_MAX - expected + 1 : 0;
    value = reference;
    state = 42;
    for (size_t batch = 0; batch < batches; ++batch) {
        if (repeat) state = 42;
        Expected ref = fill(data, n, &state);
        observing = 1;
        uint64_t start = nanos();
        int error = reduce(data, n, value, &value);
        elapsed += nanos() - start;
        observing = 0;
        if (mode && batch == batches - 1) {
            if (error != 1 || value != ref.last || value + batch * n != failure) abort();
            consumed = failure + 1;
        } else {
            reference += ref.sum;
            if (error || value != reference) abort();
        }
    }
    if (allocations || releases || resizes) abort();
#endif
    printf("%zu %zu %zu %zu %zu %zu %zu %zu %zu %llu\n",
           consumed, hits, expected, failure, allocations, resizes, releases, largest, growth_live,
           (unsigned long long)elapsed);
    free(data);
    return 0;
}
