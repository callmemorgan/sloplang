// Writes down what each piece of a parallel run costs, in the thread that ran
// it. A thread's own instructions barely depend on how busy the computer is.
// So parallel.py can place the same pieces on the workers of an idle computer.
// Its cycles and its processor time tell whether that picture is right.
#ifndef PIECES_H
#define PIECES_H

#include <linux/perf_event.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

typedef struct { uint64_t instructions, cycles, nanoseconds; } PieceCost;
typedef struct { uint32_t turn, piece, worker; PieceCost cost; } Piece;

enum { PIECES_MOST = 1 << 20 };
static Piece *piece_log;
static uint32_t piece_count, piece_workers;
static int piece_main = -1;
static _Thread_local int piece_fd = -1;
static _Thread_local uint32_t piece_worker;

static void piece_fail(const char *reason) {
    fprintf(stderr, "pieces: %s\n", reason);
    _exit(97);
}

static int piece_event(uint64_t event, int leader) {
    struct perf_event_attr a = {.type = PERF_TYPE_HARDWARE, .size = sizeof a, .config = event, .exclude_kernel = 1,
                                .exclude_hv = 1, .read_format = PERF_FORMAT_GROUP | PERF_FORMAT_TOTAL_TIME_ENABLED |
                                                                PERF_FORMAT_TOTAL_TIME_RUNNING};
    int fd = (int)syscall(SYS_perf_event_open, &a, 0, -1, leader, 0);
    if (fd < 0) piece_fail("cannot count instructions");
    return fd;
}

static void piece_open(void) {
    piece_fd = piece_event(PERF_COUNT_HW_INSTRUCTIONS, -1);
    piece_event(PERF_COUNT_HW_CPU_CYCLES, piece_fd);
    piece_worker = __atomic_fetch_add(&piece_workers, 1, __ATOMIC_RELAXED);
}

static PieceCost piece_read(int fd) {
    uint64_t v[5];
    struct timespec t;
    if (read(fd, v, sizeof v) != sizeof v) piece_fail("cannot read the count");
    if (v[1] != v[2]) piece_fail("another profiler took the counters");
    clock_gettime(CLOCK_THREAD_CPUTIME_ID, &t);
    return (PieceCost){v[3], v[4], (uint64_t)t.tv_sec * 1000000000 + (uint64_t)t.tv_nsec};
}

static PieceCost piece_now(void) {
    if (piece_fd < 0) piece_open();
    return piece_read(piece_fd);
}

static void piece_done(uint32_t turn, uint32_t piece, PieceCost start) {
    PieceCost end = piece_now();
    uint32_t i = __atomic_fetch_add(&piece_count, 1, __ATOMIC_RELAXED);
    if (i >= PIECES_MOST) piece_fail("too many pieces");
    piece_log[i] = (Piece){turn, piece, piece_worker, {end.instructions - start.instructions, end.cycles - start.cycles,
                                                       end.nanoseconds - start.nanoseconds}};
}

__attribute__((constructor)) static void piece_begin(void) {
    piece_log = calloc(PIECES_MOST, sizeof *piece_log);
    if (!piece_log) piece_fail("out of memory");
    piece_open();
    piece_main = piece_fd;
}

// One line for the main thread, then one per piece in the order they ended.
__attribute__((destructor)) static void piece_end(void) {
    const char *path = getenv("PIECES");
    if (!path) return;
    PieceCost all = piece_read(piece_main);
    FILE *out = fopen(path, "w");
    if (!out) piece_fail("cannot write the pieces");
    fprintf(out, "0 0 0 %llu %llu %llu\n", (unsigned long long)all.instructions, (unsigned long long)all.cycles,
            (unsigned long long)all.nanoseconds);
    for (uint32_t i = 0; i < piece_count; ++i) {
        const Piece *p = piece_log + i;
        fprintf(out, "%u %u %u %llu %llu %llu\n", p->turn, p->piece, p->worker, (unsigned long long)p->cost.instructions,
                (unsigned long long)p->cost.cycles, (unsigned long long)p->cost.nanoseconds);
    }
    fclose(out);
}
#endif
