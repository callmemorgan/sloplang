#ifndef SLOP_PROCESS_POOL_H
#define SLOP_PROCESS_POOL_H
#ifdef __linux__
#include <sys/syscall.h>
#endif

// Included by process.h. The dispatcher is serial. Only the child processes
// run concurrently, with a private stdin snapshot and output pipes per job.
typedef struct {
    SlopChild child;
    size_t id, elapsed;
    int watch;
    bool occupied;
} SlopSlot;

typedef struct {
    SlopExternalBytes resource;
    SlopArena *owner;
    Words key;
    size_t limit, first, count;
    size_t ready[SLOP_JOB_LIMIT];
    SlopSlot slots[];
} SlopPool;

// The key is a fresh arena object, never an address supplied as an integer.
// Its contents are irrelevant. Closing a pool invalidates all its aliases.
static SlopPool *slop_pool;

// Both pipes can reach EOF just before the leader exits. Reuse one freed
// descriptor to wake poll on exit instead of sleeping through that gap.
// A failed or unavailable pidfd falls back to the ordinary waitid timer.
static inline int slop_pool_watch(pid_t pid) {
#if defined(SYS_pidfd_open) && defined(_GNU_SOURCE) && !defined(SLOP_NO_PIDFD)
    int fd = (int)syscall(SYS_pidfd_open, pid, 0);
    if (fd >= 0) return fd;
#else
    (void)pid;
#endif
    return -2;
}

static inline void slop_pool_release(uint8_t *data, size_t ignored) {
    (void)ignored;
    SlopPool *pool = (SlopPool *)(void *)data;
    slop_pool = NULL;
    for (size_t i = 0; i < pool->limit; ++i) {
        if (!pool->slots[i].occupied) continue;
        if (pool->slots[i].watch >= 0) close(pool->slots[i].watch);
        SlopChild *child = &pool->slots[i].child;
        if (child->pid) {
            // Do not signal a group if another reaper already took the PID or
            // if the job exited by itself.
            siginfo_t info = {0};
            int rc;
            do { rc = waitid(P_PID, (id_t)child->pid, &info, WEXITED | WNOHANG | WNOWAIT); }
            while (rc && errno == EINTR);
            if (!rc && info.si_pid) slop_reap_child(child);
            else if (!rc || errno != ECHILD) slop_finish_child(child, SLOP_CAPTURE + ECANCELED);
        }
        slop_collect(child, NULL, NULL);
    }
    slop_restore_signals();
}

static inline size_t sl_0N_proc_pool_close(Words key) {
    SlopPool *pool = slop_pool;
    if (!pool || pool->key != key) return EBADF;
    SlopExternalBytes **item = &pool->owner->external;
    while (*item != &pool->resource) item = &(*item)->next;
    *item = pool->resource.next;
    slop_pool_release((uint8_t *)pool, 0);
    free(pool);
    return 0;
}

static inline size_t sl_0N_proc_pool_open(Words key, size_t limit) {
    if (!limit || limit > SLOP_JOB_LIMIT) return EINVAL;
    if (slop_pool) return EBUSY;
    slop_init_collections();
    SlopPool *pool = calloc(1, sizeof *pool + limit * sizeof(SlopSlot));
    if (!pool) return ENOMEM;
    int rc = slop_watch_signals();
    if (rc) { free(pool); return (size_t)rc; }
    pool->owner = slop_current_arena;
    pool->key = key;
    pool->limit = limit;
    pool->resource = (SlopExternalBytes){
        pool->owner->external, (uint8_t *)pool, 0, slop_pool_release
    };
    pool->owner->external = &pool->resource;
    slop_pool = pool;
    return 0;
}

static inline void slop_pool_completed(SlopPool *pool, size_t i) {
    SlopSlot *slot = pool->slots + i;
    if (slot->watch >= 0) close(slot->watch);
    slot->watch = -1;
    if (slot->child.pid) slot->elapsed = sl_monotonic_ms() - slot->child.start;
    slot->child.pid = 0;
    pool->ready[(pool->first + pool->count) % pool->limit] = i;
    ++pool->count;
}

// Return admission errors immediately. Once admitted, even a launch failure
// has a completion carrying the caller's ID. No argument memory is retained.
static inline size_t sl_0N_proc_pool_submit(Words key, size_t id, Strings args, size_t count,
                                            Bytes input, size_t timeout) {
    SlopPool *pool = slop_pool;
    if (!pool || pool->key != key) return EBADF;
    if (slop_interrupt) return sl_0N_proc_pool_close(key);
    size_t index = pool->limit;
    for (size_t i = 0; i < pool->limit; ++i) {
        if (!pool->slots[i].occupied) index = i;
        else if (pool->slots[i].id == id) return EEXIST;
    }
    if (index == pool->limit) return EAGAIN;
    SlopSlot *slot = pool->slots + index;
    *slot = (SlopSlot){.id = id, .occupied = true, .watch = -1, .child.fd = {-1, -1}};
    int rc = slop_launch(&slot->child, args, 0, count, input, timeout, NULL);
    if (rc) {
        slot->child = (SlopChild){.fd = {-1, -1}, .result = SLOP_LAUNCH + (size_t)rc};
        slop_pool_completed(pool, index);
    }
    return 0;
}

static inline size_t sl_0N_proc_pool_cancel(Words key, size_t id) {
    SlopPool *pool = slop_pool;
    if (!pool || pool->key != key) return EBADF;
    for (size_t i = 0; i < pool->limit; ++i) {
        SlopSlot *slot = pool->slots + i;
        if (!slot->occupied || slot->id != id) continue;
        if (slot->child.pid) {
            int delay = 0;
            if (!slop_child_ready(&slot->child, &delay, true)) slop_finish_child(&slot->child, 0);
            slop_pool_completed(pool, i);
        }
        return 0;
    }
    return ENOENT;
}

enum { SLOP_POOL_IDLE, SLOP_POOL_DONE, SLOP_POOL_DATA, SLOP_POOL_EOF };

// Poll stdin in the same loop as all the child pipes. A producer can leave
// stdin open waiting for a result. Never wait to fill a partial input block.
static inline size_t sl_0N_proc_pool_wait(Words key, size_t request, bool block, Words result,
                                          Buffer output, Buffer errors) {
    SlopPool *pool = slop_pool;
    if (!pool || pool->key != key) return EBADF;
    if (result == key || output == errors) return EINVAL;
    result->len = 0;
    sl_buf_clear(output);
    sl_buf_clear(errors);
    if (request > 65536) request = 65536;
    for (;;) {
        if (slop_interrupt) return sl_0N_proc_pool_close(key);
        struct pollfd fds[2 * SLOP_JOB_LIMIT + 1];
        nfds_t n = 0;
        int delay = 10;
        for (size_t i = 0; i < pool->limit; ++i) {
            SlopSlot *slot = pool->slots + i;
            SlopChild *child = &slot->child;
            if (!child->pid) continue;
            if (slop_child_ready(child, &delay, true)) slop_pool_completed(pool, i);
            else if (child->fd[0] < 0 && child->fd[1] < 0) {
                if (slot->watch == -1) slot->watch = slop_pool_watch(child->pid);
                if (slot->watch < 0) delay = 1;
                fds[n++] = (struct pollfd){slot->watch, POLLIN, 0};
            } else {
                for (int j = 0; j < 2; ++j) fds[n++] = (struct pollfd){child->fd[j], POLLIN, 0};
            }
        }
        if (slop_interrupt) return sl_0N_proc_pool_close(key);
        if (pool->count) {
            SlopSlot *slot = pool->slots + pool->ready[pool->first];
            pool->first = (pool->first + 1) % pool->limit;
            --pool->count;
            sl_word_push(result, SLOP_POOL_DONE);
            sl_word_push(result, slot->id);
            sl_word_push(result, slot->child.result);
            sl_word_push(result, slot->elapsed);
            slop_collect(&slot->child, output, errors);
            *slot = (SlopSlot){0};
            return 0;
        }
        if (!block || (!n && !request)) {
            sl_word_push(result, SLOP_POOL_IDLE);
            return 0;
        }
        if (!n) delay = 100;
        if (request) {
            if (slop_stdin_finished()) {
                sl_word_push(result, SLOP_POOL_EOF);
                return 0;
            }
            fds[n++] = (struct pollfd){STDIN_FILENO, POLLIN, 0};
        }
        if (poll(fds, n, delay) < 0) {
            if (errno == EINTR) continue;
            return (size_t)errno;
        }
        if (!request || !fds[n-1].revents || slop_interrupt) continue;
        if (fds[n-1].revents & POLLNVAL) return EBADF;
        if (output->cap < request)
            output->data = slop_grow_array(output->data, &output->cap, request, 1);
        ssize_t bytes = read(STDIN_FILENO, output->data, request);
        if (bytes < 0) {
            if (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR) continue;
            return (size_t)errno;
        }
        output->len = (size_t)bytes;
        if (!bytes) slop_stdin_eof = true;
        sl_word_push(result, bytes ? SLOP_POOL_DATA : SLOP_POOL_EOF);
        return 0;
    }
}
#endif
