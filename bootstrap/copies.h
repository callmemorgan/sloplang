#ifndef SLOP_COPIES_H
#define SLOP_COPIES_H

// run_copies forks one child for each index. A child owns a private view of
// all memory, so nothing that it changes reaches the caller or a sibling. It
// sends one reply through a pipe: the length, then the bytes. The caller adds
// the replies only when every child sent a whole one and exited normally.
// After heap_share, new heap words and new keys in one map belong to all of
// them, and the caller keeps those under the same condition. Otherwise a copy
// can call run_copies too, and is the caller for its own copies. Those end with
// it on Linux. Elsewhere they could go on alone, so it gets false instead.
enum { SLOP_COPY_LIMIT = 256 };
#ifdef __linux__
enum { SLOP_COPIES_NEST = 1 };
#else
enum { SLOP_COPIES_NEST = 0 };
#endif
typedef Bytes (*SlopCopyVisit)(const void *, size_t);

typedef struct {
    pid_t pid;
    int fd;
    uint8_t *data;
    size_t len, cap;
} SlopCopy;

static int slop_copy_reply = -1; // where this copy sends its reply

static _Noreturn void slop_copy_child(SlopCopy *copies, size_t i, int fd, pid_t parent,
                                      const void *context, SlopCopyVisit visit) {
    slop_in_copy = true;
    slop_workers_active = true; // Refuses nested workers.
#ifdef __linux__
    if (prctl(PR_SET_PDEATHSIG, SIGKILL) || getppid() != parent) _Exit(2);
#else
    (void)parent;
#endif
    for (size_t j = 0; j <= i; ++j) close(copies[j].fd);
    // A copy of a copy has no use for the pipe of the copy it came from.
    if (slop_copy_reply >= 0) close(slop_copy_reply);
    slop_copy_reply = fd;
#ifdef SLOP_SHARING
    slop_share_enter();
#endif
    Bytes reply = visit(context, i);
    uint64_t size = reply.len;
    for (int part = 0; part < 2; ++part) {
        const uint8_t *data = part ? reply.data : (const uint8_t *)&size;
        size_t left = part ? reply.len : sizeof size;
        while (left) {
            ssize_t n = write(fd, data, left);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) _Exit(2);
            data += n;
            left -= (size_t)n;
        }
    }
    _Exit(0);
}

// Read what is there. False ends the whole call. A closed pipe has to follow
// a complete reply.
static inline bool slop_copy_read(SlopCopy *c) {
    if (c->len == c->cap) {
        size_t cap = c->cap ? c->cap * 2 : 65536;
        uint8_t *data = cap > c->cap && cap <= PTRDIFF_MAX ? realloc(c->data, cap) : NULL;
        if (!data) return false;
        c->data = data;
        c->cap = cap;
    }
    ssize_t n = read(c->fd, c->data + c->len, c->cap - c->len);
    if (n < 0) return errno == EINTR || errno == EAGAIN;
    if (n) {
        c->len += (size_t)n;
        return true;
    }
    close(c->fd);
    c->fd = -1;
    uint64_t size;
    if (c->len < sizeof size) return false;
    memcpy(&size, c->data, sizeof size);
    return size == c->len - sizeof size;
}

// Collect every child, and stop those still running when the call has failed.
static inline bool slop_copy_reap(SlopCopy *copies, size_t started, bool ok) {
    for (size_t i = 0; i < started; ++i) {
        if (copies[i].fd >= 0) close(copies[i].fd);
        if (!ok) kill(copies[i].pid, SIGKILL);
    }
    for (size_t i = 0; i < started; ++i) {
        int status;
        pid_t rc;
        do { rc = waitpid(copies[i].pid, &status, 0); } while (rc < 0 && errno == EINTR);
        if (rc < 0 || !WIFEXITED(status) || WEXITSTATUS(status)) ok = false;
    }
    return ok;
}

static inline bool slop_run_copies(size_t count, Buffer out, Words ends,
                                   const void *context, SlopCopyVisit visit) {
#ifdef SLOP_SHARING
    if (slop_in_copy && slop_sharing()) _Exit(2);
#endif
    require((slop_in_copy || !slop_workers_active) && !slop_out.active && !slop_crew && !slop_pool,
            "run_copies needs a program with no active workers");
    if (count > SLOP_COPY_LIMIT || !count || (slop_in_copy && !SLOP_COPIES_NEST)) {
#ifdef SLOP_SHARING
        slop_share_close(!count);
#endif
        return !count;
    }
    // Whatever is still buffered would otherwise be in every copy.
    slop_check_write(fflush(stdout) == 0 && !ferror(stdout), "output error");
    SlopCopy copies[SLOP_COPY_LIMIT];
    struct pollfd ready[SLOP_COPY_LIMIT];
    pid_t parent = getpid();
    size_t started = 0;
    bool ok = true;
    // A program that starts with SIGCHLD ignored can't see how a child ended.
    struct sigaction was, usual = {.sa_handler = SIG_DFL};
    (void)sigemptyset(&usual.sa_mask);
    (void)sigaction(SIGCHLD, &usual, &was);
    while (ok && started < count) {
        SlopCopy *c = copies + started;
        *c = (SlopCopy){.fd = -1};
        int fds[2];
        if (pipe(fds)) { ok = false; break; }
        (void)fcntl(fds[0], F_SETFD, FD_CLOEXEC);
        (void)fcntl(fds[1], F_SETFD, FD_CLOEXEC);
        c->fd = fds[0];
        c->pid = fork();
        if (!c->pid) slop_copy_child(copies, started, fds[1], parent, context, visit);
        close(fds[1]);
        if (c->pid < 0) { close(fds[0]); ok = false; }
        else ++started;
    }
    for (size_t open = started; ok && open;) {
        for (size_t i = 0; i < started; ++i)
            ready[i] = (struct pollfd){copies[i].fd, POLLIN, 0};
        int n = poll(ready, (nfds_t)started, -1);
        if (n < 0 && errno != EINTR) ok = false;
        for (size_t i = 0; ok && n > 0 && i < started; ++i) {
            if (!ready[i].revents) continue;
            ok = slop_copy_read(copies + i);
            if (copies[i].fd < 0) --open;
        }
    }
    ok = slop_copy_reap(copies, started, ok);
    (void)sigaction(SIGCHLD, &was, NULL);
#ifdef SLOP_SHARING
    slop_share_close(ok);
#endif
    // Check and reserve both destinations before changing either.
    size_t total = 0;
    for (size_t i = 0; ok && i < count; ++i) {
        size_t size = copies[i].len - sizeof(uint64_t);
        if (size > SIZE_MAX - out->len - total) ok = false;
        else total += size;
    }
    if (ok && count > SIZE_MAX - ends->len) ok = false;
    if (ok) {
        if (total > out->cap - out->len)
            out->data = slop_grow_array(out->data, &out->cap, out->len + total, sizeof *out->data);
        if (count > ends->cap - ends->len)
            ends->data = slop_grow_array(ends->data, &ends->cap, ends->len + count, sizeof *ends->data);
        for (size_t i = 0; i < count; ++i) {
            size_t size = copies[i].len - sizeof(uint64_t);
            if (size) memcpy(out->data + out->len, copies[i].data + sizeof(uint64_t), size);
            out->len += size;
            ends->data[ends->len++] = out->len;
        }
    }
    for (size_t i = 0; i < started; ++i) free(copies[i].data);
    return ok;
}

#endif
