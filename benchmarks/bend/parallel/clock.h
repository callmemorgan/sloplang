// Runs the scheduler of pair.h against a clock that ignores everything else on
// this computer. Each thread's time is the number of instructions it has run.
// Only the thread that is furthest behind may go on, and it hands over at the
// next fork. So the run is slow, but its schedule is the one that an idle
// computer would see, and it hardly changes from run to run.
#ifndef PAIR_CLOCK_H
#define PAIR_CLOCK_H

#include "pieces.h"

enum { CLOCK_THREADS = 64 };
static pthread_mutex_t clock_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t clock_turn[CLOCK_THREADS];
static uint64_t clock_time[CLOCK_THREADS];
static uint64_t clock_wake, clock_cost;  // To wake a thread and to look at the clock.
static bool clock_awake[CLOCK_THREADS];
static int clock_threads, clock_holder;
static _Thread_local int clock_me;
static _Thread_local uint64_t clock_seen;

static void clock_add(void) {
    uint64_t now = piece_now().instructions, spent = now - clock_seen;
    clock_time[clock_me] += spent > clock_cost ? spent - clock_cost : 0;
    clock_seen = now;
}

// Let the thread go on that is furthest behind. Returns when that's this one.
static void clock_pass(void) {
    int next = -1;
    for (int i = 0; i < clock_threads; ++i)
        if (clock_awake[i] && (next < 0 || clock_time[i] < clock_time[next])) next = i;
    if (next < 0) piece_fail("every thread is waiting");
    clock_holder = next;
    if (next != clock_me) pthread_cond_signal(clock_turn + next);
    while (clock_holder != clock_me) pthread_cond_wait(clock_turn + clock_me, &clock_lock);
    clock_seen = piece_now().instructions;
}

static void clock_step(void) {
    pthread_mutex_lock(&clock_lock);
    clock_add();
    clock_pass();
    pthread_mutex_unlock(&clock_lock);
}

// The caller holds `held` and has nothing to do.
static void clock_sleep(pthread_mutex_t *held) {
    pthread_mutex_unlock(held);
    pthread_mutex_lock(&clock_lock);
    clock_add();
    clock_awake[clock_me] = false;
    clock_pass();
    pthread_mutex_unlock(&clock_lock);
    pthread_mutex_lock(held);
}

// Everybody who waits looks again, a little later than this moment.
static void clock_notify(void) {
    pthread_mutex_lock(&clock_lock);
    clock_add();
    uint64_t when = clock_time[clock_me] + clock_wake;
    for (int i = 0; i < clock_threads; ++i) {
        if (clock_awake[i]) continue;
        clock_awake[i] = true;
        if (clock_time[i] < when) clock_time[i] = when;
    }
    pthread_mutex_unlock(&clock_lock);
}

static void clock_open(size_t threads) {
    const char *wake = getenv("PAIR_WAKE");
    if (threads > CLOCK_THREADS) piece_fail("too many threads");
    clock_wake = wake ? strtoull(wake, NULL, 10) : 0;
    for (size_t i = 0; i < threads; ++i) {
        pthread_cond_init(clock_turn + i, NULL);
        clock_awake[i] = true;
    }
    // Find out what an empty step costs while this is the only thread.
    clock_threads = 1;
    clock_seen = piece_now().instructions;
    for (int i = 0; i < 1000; ++i) clock_step();
    clock_cost = clock_time[0] / 1000;
    clock_threads = (int)threads;
    clock_time[0] = clock_seen = piece_now().instructions;
}

static void clock_join(int me) {
    clock_me = me;
    pthread_mutex_lock(&clock_lock);
    clock_time[me] = clock_time[0];
    while (clock_holder != me) pthread_cond_wait(clock_turn + me, &clock_lock);
    clock_seen = piece_now().instructions;
    pthread_mutex_unlock(&clock_lock);
}

__attribute__((destructor)) static void clock_report(void) {
    const char *path = getenv("PAIR_CLOCK");
    if (!path || !clock_threads) return;
    clock_add();
    FILE *out = fopen(path, "w");
    if (!out) piece_fail("cannot write the clock");
    fprintf(out, "%llu %zu\n", (unsigned long long)clock_time[0], pair_given);
    fclose(out);
}
#endif
