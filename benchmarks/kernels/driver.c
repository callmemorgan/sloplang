// Run one kernel on one workload and report what it cost. Linux only.
// The adapters decode the workload before any measurement starts.
#define _GNU_SOURCE
#include <errno.h>
#include <inttypes.h>
#include <linux/perf_event.h>
#include <malloc.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

void bench_prepare(const uint8_t *data, size_t len);
int bench_run(int64_t out[4]);
// Optional. Passes state that the kernel leaves with its caller to bench_use,
// outside the measured code.
__attribute__((weak)) void bench_check(void);

// Replace the allocator's entry points, so that calls from Rust's and C++'s
// libraries count too. glibc keeps the real ones under these names.
void *__libc_malloc(size_t);
void *__libc_calloc(size_t, size_t);
void *__libc_realloc(void *, size_t);
void *__libc_memalign(size_t, size_t);
void __libc_free(void *);
static int observing;
static size_t allocations, resizes, releases, live, peak;

static void grow(size_t bytes) {
    live += bytes;
    if (live > peak) peak = live;
}

static void *made(void *p) {
    if (observing && p) {
        ++allocations;
        grow(malloc_usable_size(p));
    }
    return p;
}

void *malloc(size_t n) { return made(__libc_malloc(n)); }
void *calloc(size_t n, size_t width) { return made(__libc_calloc(n, width)); }
void *memalign(size_t align, size_t n) { return made(__libc_memalign(align, n)); }
void *aligned_alloc(size_t align, size_t n) { return memalign(align, n); }
int posix_memalign(void **p, size_t align, size_t n) { return (*p = memalign(align, n)) ? 0 : 12; }

void *realloc(void *p, size_t n) {
    if (!p) return malloc(n);
    size_t before = observing ? malloc_usable_size(p) : 0;
    void *q = __libc_realloc(p, n);
    if (observing && q) {
        ++resizes;
        live -= before;
        grow(malloc_usable_size(q));
    }
    return q;
}

void free(void *p) {
    if (observing && p) {
        ++releases;
        live -= malloc_usable_size(p);
    }
    __libc_free(p);
}

// The adapters pass every output buffer here. The first run hashes it, so
// that no compiler can skip the work. Measured runs only make the call.
static int hashing;
static uint64_t digest = 14695981039346656037u;
void bench_use(const void *data, size_t bytes) {
    if (!hashing) return;
    for (size_t i = 0; i < bytes; ++i) digest = (digest ^ ((const uint8_t *)data)[i]) * 1099511628211u;
    digest = (digest ^ bytes) * 1099511628211u;
}

// Open a hardware counter. If the caller can do without, return -1 where the computer doesn't allow or have one.
static int counter(uint64_t event, int optional) {
    struct perf_event_attr attr = {.type = PERF_TYPE_HARDWARE, .size = sizeof attr, .config = event,
        .disabled = 1, .exclude_kernel = 1, .exclude_hv = 1,
        .read_format = PERF_FORMAT_TOTAL_TIME_ENABLED | PERF_FORMAT_TOTAL_TIME_RUNNING};
    int fd = (int)syscall(SYS_perf_event_open, &attr, 0, -1, -1, 0);
    if (fd < 0 && optional && (errno == EACCES || errno == EPERM || errno == ENOENT || errno == ENOSYS || errno == EOPNOTSUPP)) return -1;
    if (fd < 0) {
        perror("cannot count instructions. See /proc/sys/kernel/perf_event_paranoid");
        exit(3);
    }
    return fd;
}

static uint64_t total(int fd) {
    uint64_t values[3];
    if (read(fd, values, sizeof values) != sizeof values || values[1] != values[2]) {
        fputs("the count covers only part of the run. Close other profilers and try again\n", stderr);
        exit(3);
    }
    return values[0];
}

static uint64_t now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000u + (uint64_t)t.tv_nsec;
}

static int compare(const void *a, const void *b) {
    uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
    return (x > y) - (x < y);
}

// Push the workload out of every cache by writing to more memory than they hold.
static void chill(void) {
    static uint8_t *other;
    const size_t bytes = (size_t)256 << 20;
    if (!other) other = __libc_malloc(bytes);
    if (!other) exit(3);
    for (size_t i = 0; i < bytes; i += 64) ++((volatile uint8_t *)other)[i];
}

// Usage: program FILE RUNS [cold | uncounted]
int main(int argc, char **argv) {
    int cold = argc == 4 && !strcmp(argv[3], "cold"), optional = argc == 4 && !strcmp(argv[3], "uncounted");
    int runs = argc == 3 || cold || optional ? atoi(argv[2]) : 0;
    FILE *file = runs ? fopen(argv[1], "rb") : NULL;
    if (!file || runs < 1 || runs > 1000) return 3;
    fseek(file, 0, SEEK_END);
    size_t len = (size_t)ftell(file);
    rewind(file);
    uint8_t *data = __libc_malloc(len + 1);
    if (!data || fread(data, 1, len, file) != len) return 3;
    fclose(file);
    bench_prepare(data, len);

    int64_t out[4] = {0}, again[4];
    hashing = 1;
    int status = bench_run(out);
    if (bench_check) bench_check();
    hashing = 0;

    enum { INSTRUCTIONS, BRANCHES, MISSES, CYCLES, EVENTS };
    static const uint64_t events[EVENTS] = {PERF_COUNT_HW_INSTRUCTIONS, PERF_COUNT_HW_BRANCH_INSTRUCTIONS,
        PERF_COUNT_HW_BRANCH_MISSES, PERF_COUNT_HW_CPU_CYCLES};
    int fds[EVENTS];
    for (int e = 0; e < EVENTS; ++e) fds[e] = counter(events[e], optional);
    static uint64_t counts[EVENTS + 1][1000];
    for (int i = 0; i < runs; ++i) {
        memset(again, 0, sizeof again);
        if (cold) chill();
        allocations = resizes = releases = live = peak = 0;
        for (int e = 0; e < EVENTS; ++e) {
            ioctl(fds[e], PERF_EVENT_IOC_RESET, 0);
            ioctl(fds[e], PERF_EVENT_IOC_ENABLE, 0);
        }
        observing = 1;
        uint64_t start = now();
        int result = bench_run(again);
        counts[EVENTS][i] = now() - start;
        observing = 0;
        for (int e = 0; e < EVENTS; ++e) ioctl(fds[e], PERF_EVENT_IOC_DISABLE, 0);
        for (int e = 0; e < EVENTS; ++e) counts[e][i] = fds[e] < 0 ? 0 : total(fds[e]);
        if (result != status || memcmp(again, out, sizeof out)) {
            fputs("a repeated run gave another answer\n", stderr);
            return 3;
        }
    }
    static const char *labels[] = {"instructions", "branches", "branch_misses", "cycles", "nanoseconds"};
    printf("{\"status\":%d,\"out\":[%" PRId64 ",%" PRId64 ",%" PRId64 ",%" PRId64 "],\"digest\":\"%016" PRIx64 "\"",
           status, out[0], out[1], out[2], out[3], digest);
    for (int e = 0; e <= EVENTS; ++e) {
        if (e < EVENTS && fds[e] < 0) {
            printf(",\"%s\":null", labels[e]);
            continue;
        }
        qsort(counts[e], (size_t)runs, sizeof **counts, compare);
        printf(",\"%s\":[%" PRIu64 ",%" PRIu64 ",%" PRIu64 "]", labels[e], counts[e][0],
               counts[e][runs / 2], counts[e][runs - 1]);
    }
    struct rusage usage;
    getrusage(RUSAGE_SELF, &usage);
    printf(",\"allocations\":%zu,\"resizes\":%zu,\"releases\":%zu,\"leaked_bytes\":%zu,\"peak_heap_bytes\":%zu"
           ",\"peak_rss_kib\":%ld}\n", allocations, resizes, releases, live, peak, usage.ru_maxrss);
    return 0;
}
