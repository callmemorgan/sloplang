#ifndef SLOP_CHUNKS_H
#define SLOP_CHUNKS_H

#include <pthread.h>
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
} SlopChunkPool;

// Claim in input order, visit without the lock, then wait for our turn
// to publish. Each worker can hold at most one unfinished output group.
static inline void *slop_chunk_worker(void *arg) {
    SlopChunkPool *pool = arg;
    require(!pthread_mutex_lock(&pool->lock), "locking chunk pool");
    while (pool->next < pool->data.len) {
        size_t start = pool->next;
        size_t end = start ? slop_chunk_end(pool->data, pool->delim, start) : pool->first_end;
        pool->next = end;
        require(!pthread_mutex_unlock(&pool->lock), "unlocking chunk pool");

        slop_output_begin();
        size_t value = pool->visit(pool->context, slice(pool->data, start, end), start);
        // Output already owns a copy. Release any unpacked bytes and vector
        // snapshots now, even when a slower predecessor is still running.
        slop_release_snapshots();

        require(!pthread_mutex_lock(&pool->lock), "locking chunk pool");
        while (pool->published != start) {
            ++pool->waiting;
            require(!pthread_cond_wait(&pool->ready, &pool->lock), "waiting for chunk output");
            --pool->waiting;
        }
        pool->sum = add(pool->sum, value);
        slop_account(&pool->written, slop_output_size());
        slop_output_end();
        pool->published = end;
        if (pool->waiting)
            require(!pthread_cond_broadcast(&pool->ready), "publishing chunk output");
    }
    require(!pthread_mutex_unlock(&pool->lock), "unlocking chunk pool");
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
        long cpus = sysconf(_SC_NPROCESSORS_ONLN);
        jobs = cpus > 0 ? (size_t)cpus : 1;
        if (jobs > 8) jobs = 8;
    }
    // Match the traversal worker limit in pt_walk_rules.
    enum { PT_MAX_WORKERS = 32 };
    if (jobs > PT_MAX_WORKERS) jobs = PT_MAX_WORKERS;
    size_t possible = first == data.len ? 1 : 2 + (data.len - first - 1) / SLOP_CHUNK_BYTES;
    if (jobs > possible) jobs = possible;
    SlopChunkPool pool = {.data = data, .delim = delim, .context = context, .visit = visit,
                          .first_end = first, .lock = PTHREAD_MUTEX_INITIALIZER,
                          .ready = PTHREAD_COND_INITIALIZER};
    pthread_t threads[PT_MAX_WORKERS - 1];
    size_t started = 0;
    slop_workers_active = true;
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
