#ifndef SLOP_CHUNKS_H
#define SLOP_CHUNKS_H

#include <pthread.h>
#include <stdatomic.h>
#include <time.h>
#include <unistd.h>

enum { SLOP_CHUNK_BYTES = 256 * 1024 };
typedef size_t (*SlopChunkVisit)(const void *, Bytes, size_t);

// A boundary belongs to the preceding chunk. Never split a record to
// satisfy a worker count, even when the whole input is one long record.
static inline size_t slop_chunk_end(Bytes data, uint8_t delim, size_t start) {
    if (data.len - start <= SLOP_CHUNK_BYTES) return data.len;
    size_t split = sl_find_byte(data, start + (SLOP_CHUNK_BYTES - 1), delim);
    return split < data.len ? split + 1 : data.len;
}

typedef struct {
    Bytes data;
    uint8_t delim;
    const void *context;
    SlopChunkVisit visit;
    size_t first_end, next, published, waiting, sum;
    SlopOutputCount written;
    pthread_mutex_t lock;
    pthread_cond_t ready;
    // A blocked writer can hold lock. Coordinate the fallback without it.
    atomic_size_t first_failure;
    atomic_bool reporting;
} SlopChunkPool;

static _Thread_local SlopChunkPool *slop_chunk_pool;
static _Thread_local size_t slop_chunk_start;

#ifdef _WIN32
static VOID CALLBACK slop_chunk_timeout(PVOID context, BOOLEAN fired) {
    (void)context;
    (void)fired;
    _Exit(2);
}
#else
static void slop_chunk_timeout(int sig) {
    (void)sig;
    _Exit(2);
}
#endif

// Start one deadline on the first failure, never on a successful write.
// Even if earlier visitors fail too, none can restart the timer. A parent
// can mask SIGALRM, so unblock it here on the thread that arms the alarm.
static void slop_chunk_failed(void) {
    SlopChunkPool *pool = slop_chunk_pool;
    size_t start = slop_chunk_start, prior = atomic_load(&pool->first_failure);
    while (start < prior && !atomic_compare_exchange_weak(&pool->first_failure, &prior, start)) {}
    if (prior != SIZE_MAX) return;
#ifdef _WIN32
    // The first failure is terminal, even when a writer holds the lock.
    HANDLE timer;
    if (!CreateTimerQueueTimer(&timer, NULL, slop_chunk_timeout, NULL, 2000, 0,
                               WT_EXECUTEONLYONCE)) _Exit(2);
#else
    sigset_t alarm_signal;
    sigemptyset(&alarm_signal);
    sigaddset(&alarm_signal, SIGALRM);
    if (signal(SIGALRM, slop_chunk_timeout) == SIG_ERR ||
        pthread_sigmask(SIG_UNBLOCK, &alarm_signal, NULL)) _Exit(2);
    alarm(2);
#endif
}

static _Noreturn void slop_chunk_park(void) {
    for (;;) {
#ifdef _WIN32
        Sleep(INFINITE);
#else
        pause();
#endif
    }
}

static void slop_chunk_report(void) {
    if (atomic_exchange(&slop_chunk_pool->reporting, true))
        slop_chunk_park(); // Another worker is already ending the process.
}

// Publication already owns the lock. In particular, a sum overflow happens
// after the current group was written. Never write that group twice.
static void slop_chunk_drain(bool reported) {
    if (reported) (void)fflush(stdout);
    else {
        slop_chunk_failed();
        slop_chunk_report();
    }
}

static void slop_chunk_stop(bool reported) {
    if (reported) {
        if (slop_out.len) (void)fwrite(slop_out.data, 1, slop_out.len, stdout);
        (void)fflush(stdout);
        return;
    }
    slop_chunk_failed();
    SlopChunkPool *pool = slop_chunk_pool;
    size_t start = slop_chunk_start;

    // Give earlier visitors a turn, including any that fail. On our turn
    // keep the lock until _Exit, so no later chunk can publish. A timed
    // condition wait would still need to reacquire a blocked writer's lock.
    struct timespec began, now, tick = {.tv_nsec = 1000000};
    if (!clock_gettime(CLOCK_MONOTONIC, &began)) {
        do {
            if (!pthread_mutex_trylock(&pool->lock)) {
                if (pool->published == start) {
                    slop_chunk_report();
                    return;
                }
                pthread_mutex_unlock(&pool->lock);
            }
            nanosleep(&tick, NULL);
        } while (!clock_gettime(CLOCK_MONOTONIC, &now) &&
                 (now.tv_sec == began.tv_sec || (now.tv_sec == began.tv_sec + 1 && now.tv_nsec < began.tv_nsec)));
    }
    // No turn within a second. Only the earliest known failure may speak.
    // Its own bytes cannot leap over the gap in the published prefix.
    if (atomic_load(&pool->first_failure) != start)
        slop_chunk_park();
    slop_chunk_failure = slop_chunk_drain;
    slop_chunk_report();
}

// Claim in input order, visit without the lock, then wait for our turn
// to publish. Each worker can hold at most one unfinished output group.
static inline void *slop_chunk_worker(void *arg) {
    SlopChunkPool *pool = arg;
    slop_chunk_pool = pool;
    require(!pthread_mutex_lock(&pool->lock), "locking chunk pool");
    while (pool->next < pool->data.len) {
        size_t start = pool->next;
        size_t end = start ? slop_chunk_end(pool->data, pool->delim, start) : pool->first_end;
        pool->next = end;
        require(!pthread_mutex_unlock(&pool->lock), "unlocking chunk pool");

        slop_output_begin();
        slop_chunk_start = start;
        slop_chunk_failure = slop_chunk_stop;
        size_t value = pool->visit(pool->context, slice(pool->data, start, end), start);
        slop_chunk_failure = slop_chunk_drain;
        // Output already owns a copy. Release any unpacked bytes and vector
        // snapshots now, even when a slower predecessor is still running.
        slop_release_snapshots();

        require(!pthread_mutex_lock(&pool->lock), "locking chunk pool");
        while (pool->published != start) {
            ++pool->waiting;
            require(!pthread_cond_wait(&pool->ready, &pool->lock), "waiting for chunk output");
            --pool->waiting;
        }
        slop_account(&pool->written, slop_output_size());
        slop_output_end();
        pool->sum = add(pool->sum, value);
        pool->published = end;
        if (pool->waiting)
            require(!pthread_cond_broadcast(&pool->ready), "publishing chunk output");
    }
    require(!pthread_mutex_unlock(&pool->lock), "unlocking chunk pool");
    slop_chunk_failure = NULL;
    slop_chunk_pool = NULL;
    slop_output_release();
    return NULL;
}

static inline size_t slop_sum_chunks(Bytes data, uint8_t delim, size_t jobs,
                                     const void *context, SlopChunkVisit visit) {
    require(!slop_workers_active && !slop_out.active, "nested parallel traversal");
    if (!data.len) return 0;
    require(visit != NULL, "missing chunk visitor");
    size_t first = slop_chunk_end(data, delim, 0);
    if (first == data.len) jobs = 1;
    if (!jobs) {
#ifdef _WIN32
        jobs = GetActiveProcessorCount(ALL_PROCESSOR_GROUPS);
        if (!jobs) jobs = 1;
#else
        long cpus = sysconf(_SC_NPROCESSORS_ONLN);
        jobs = cpus > 0 ? (size_t)cpus : 1;
#endif
        if (jobs > 8) jobs = 8;
    }
    // Match the traversal worker limit in pt_walk_rules.
    enum { PT_MAX_WORKERS = 32 };
    if (jobs > PT_MAX_WORKERS) jobs = PT_MAX_WORKERS;
    size_t possible = first == data.len ? 1 : 2 + (data.len - first - 1) / SLOP_CHUNK_BYTES;
    if (jobs > possible) jobs = possible;
    SlopChunkPool pool = {.data = data, .delim = delim, .context = context, .visit = visit,
                          .first_failure = SIZE_MAX, .first_end = first, .lock = PTHREAD_MUTEX_INITIALIZER,
                          .ready = PTHREAD_COND_INITIALIZER};
    pthread_t threads[PT_MAX_WORKERS - 1];
    size_t started = 0;
    slop_begin_workers();
    // A failed launch leaves the unclaimed suffix available to the caller
    // and every worker already started. The caller always participates.
    while (started + 1 < jobs) {
        if (pthread_create(&threads[started], NULL, slop_chunk_worker, &pool)) break;
        ++started;
    }
    slop_chunk_worker(&pool);
    for (size_t i = 0; i < started; ++i)
        require(!pthread_join(threads[i], NULL), "joining chunk worker");
    slop_workers_active = false;
    require(!pthread_cond_destroy(&pool.ready), "releasing chunk condition");
    require(!pthread_mutex_destroy(&pool.lock), "releasing chunk lock");
    slop_account(&slop_written, pool.written.bytes);
    if (pool.written.overflow) slop_written.overflow = true;
    return pool.sum;
}

#endif
