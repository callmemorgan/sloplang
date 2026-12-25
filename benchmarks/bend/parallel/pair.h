// What `let a b = f(x) g(y)` could turn into when both calls are pure. The
// caller offers g(y), runs f(x) and then runs g(y) itself unless an idle
// thread has taken it. This is a prototype. Slop's compiler doesn't use it.
//
// A busy thread keeps its offers to itself and only looks at one shared
// number. When a thread is out of work, the next fork anywhere hands over the
// oldest offer of the thread that reaches it. The oldest one covers the most
// work, so an uneven split repairs itself.
#ifndef PAIR_H
#define PAIR_H

#include <pthread.h>
#include <stdatomic.h>

typedef struct PairJob PairJob;
struct PairJob {
    PairJob *older, *newer;
    void (*run)(PairJob *);
    size_t depth;      // The caller's, so the recursion limit stops the same call.
    const char *trap;
    bool given, done;  // Read and written under the lock once the job is given.
};

static _Atomic int pair_hungry;  // Idle threads that nobody has promised a job.
static size_t pair_threads;      // 0 until the first fork, then 1 or more.
static pthread_mutex_t pair_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t pair_news = PTHREAD_COND_INITIALIZER;
static PairJob *pair_first, *pair_last;  // Given jobs that no thread has started.
static _Thread_local PairJob *pair_oldest, *pair_newest;
static _Thread_local PairJob *pair_away;  // Given and not collected yet, the last one first.
// The race detector loses track of longjmp with this C library, so use the compiler's own.
typedef void *PairLanding[5];
static _Thread_local PairLanding *pair_landing;
static _Thread_local const char *pair_reason;
static size_t pair_given;

#ifdef PAIR_CLOCK
#include "clock.h"
#define PAIR_SLEEP() clock_sleep(&pair_lock)
#define PAIR_NOTIFY() clock_notify()
#define PAIR_STEP() clock_step()
#else
#define PAIR_SLEEP() pthread_cond_wait(&pair_news, &pair_lock)
#define PAIR_NOTIFY() pthread_cond_broadcast(&pair_news)
#define PAIR_STEP() ((void)0)
#endif

static void pair_execute(PairJob *job) {
    PairJob *oldest = pair_oldest, *newest = pair_newest, *away = pair_away;
    PairLanding *outer = pair_landing, here;
    size_t depth = slop_stack_depth;
    pair_oldest = pair_newest = pair_away = NULL;
    pair_landing = &here;
    slop_stack_depth = job->depth;
    if (__builtin_setjmp(here)) job->trap = pair_reason;
    else job->run(job);
    slop_stack_depth = depth;
    pair_landing = outer;
    pair_oldest = oldest;
    pair_newest = newest;
    pair_away = away;
}

// Wait for a job or, for a caller, for the one it gave away. Holds the lock.
static void pair_wait(const PairJob *mine) {
    atomic_fetch_add_explicit(&pair_hungry, 1, memory_order_relaxed);
    while (!pair_first && !(mine && mine->done)) PAIR_SLEEP();
    if (mine && mine->done) {
        atomic_fetch_sub_explicit(&pair_hungry, 1, memory_order_relaxed);
        return;
    }
    PairJob *job = pair_first;
    pair_first = job->newer;
    if (!pair_first) pair_last = NULL;
    pthread_mutex_unlock(&pair_lock);
    pair_execute(job);
    pthread_mutex_lock(&pair_lock);
    job->done = true;
    PAIR_NOTIFY();
}

static void pair_collect(void) {
    pthread_mutex_lock(&pair_lock);
    while (!pair_away->done) pair_wait(pair_away);
    pthread_mutex_unlock(&pair_lock);
    pair_away = pair_away->older;
}

// The patched runtime calls this before it reports a failed check. A pure call
// owns nothing, so a thread can drop one and hand the reason to its caller.
// Jobs that it gave away live in the frames it's about to drop.
static void pair_catch(const char *reason) {
    if (pair_landing) {
        while (pair_away) pair_collect();
        pair_reason = reason;
        __builtin_longjmp(*pair_landing, 1);
    }
    if (pair_threads > 1) {
        // Skip the cleanup at exit, because other threads may still be reading.
        fflush(stdout);
        slop_workers_active = true;
    }
}

static void *pair_worker(void *id) {
#ifdef PAIR_CLOCK
    clock_join((int)(intptr_t)id);
#else
    (void)id;
#endif
    pthread_mutex_lock(&pair_lock);
    for (;;) pair_wait(NULL);
    return NULL;
}

__attribute__((noinline, cold)) static void pair_start(void) {
    const char *jobs = getenv("PAIR_JOBS");
    size_t want = jobs ? strtoul(jobs, NULL, 10) : 1;
    if (want < 2) want = 1;
#ifdef PAIR_CLOCK
    clock_open(want);
#endif
    pair_threads = 1;
    while (pair_threads < want) {
        pthread_t id;
        if (pthread_create(&id, NULL, pair_worker, (void *)(intptr_t)pair_threads)) break;
        pthread_detach(id);
        ++pair_threads;
    }
}

__attribute__((noinline, cold)) static void pair_give(void) {
    pthread_mutex_lock(&pair_lock);
    PairJob *job = pair_oldest;
    if (job && atomic_load_explicit(&pair_hungry, memory_order_relaxed) > 0) {
        atomic_fetch_sub_explicit(&pair_hungry, 1, memory_order_relaxed);
        pair_oldest = job->newer;
        if (pair_oldest) pair_oldest->older = NULL;
        else pair_newest = NULL;
        job->given = true;
        job->older = pair_away;
        pair_away = job;
        job->newer = NULL;
        if (pair_last) pair_last->newer = job;
        else pair_first = job;
        pair_last = job;
        ++pair_given;
        PAIR_NOTIFY();
    }
    pthread_mutex_unlock(&pair_lock);
}

// The first call from outside picks between the plain function and its copy that
// forks. That way a run on one thread pays nothing.
static inline bool pair_solo(void) {
    if (__builtin_expect(!pair_threads, 0)) pair_start();
    return pair_threads == 1;
}

static inline void pair_offer(PairJob *job) {
    job->depth = slop_stack_depth;
    job->older = pair_newest;
    if (pair_newest) pair_newest->newer = job;
    else pair_oldest = job;
    pair_newest = job;
    PAIR_STEP();
    if (__builtin_expect(atomic_load_explicit(&pair_hungry, memory_order_relaxed) > 0, 0)) pair_give();
}

// The first call has returned by now, so a trap in the second one is the failure
// that a run on one thread would have met first.
__attribute__((noinline)) static void pair_await(PairJob *job) {
    pair_collect();
    if (job->trap) slop_fail_check(job->trap);
}

// True when the job is still ours, so the caller has to run it.
static inline bool pair_take(PairJob *job) {
    if (__builtin_expect(job->given, 0)) {
        pair_await(job);
        return false;
    }
    pair_newest = job->older;
    if (pair_newest) pair_newest->newer = NULL;
    else pair_oldest = NULL;
    return true;
}
#endif
