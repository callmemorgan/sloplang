#ifndef SLOP_WORKERS_H
#define SLOP_WORKERS_H

// One shared mapping and one sequenced control socket per child. The
// dispatcher is the only writer and cannot reuse the slot until it has
// the reply. The child sees a read-only mapping. No heap pointers cross
// the boundary and publication and acknowledgement are separate packets.
#include <sys/socket.h>
#ifdef __linux__
#include <sys/prctl.h>
#endif
#if defined(__APPLE__) || !defined(SOCK_SEQPACKET) || !defined(SOCK_CLOEXEC) || !defined(MSG_NOSIGNAL)
// Darwin declares SOCK_SEQPACKET but rejects it for Unix sockets.
// A stream carries one fixed-size task, one result and a one-byte ack.
#define SLOP_CREW_STREAM
#endif

typedef struct { uint32_t tag; size_t value; } SlopCrewRow;
typedef struct { size_t number, count; } SlopCrewTask;
typedef struct { size_t number, success, value; } SlopPublication;

typedef struct {
    pid_t pid;
    int fd;
    SlopCrewRow *data;
    uint8_t *marks;
    size_t ticket;
    SlopCrewTask task;
    SlopPublication result;
#ifdef SLOP_CREW_STREAM
    size_t received; // A timed wait may end partway through a publication.
#endif
    bool pending, published;
} SlopCrewSlot;

typedef struct {
    size_t key, workers, rows, mark_bytes, issued, next;
    size_t receipt[5];
    bool selected;
    SlopCrewSlot slots[];
} SlopCrew;

static SlopCrew *slop_crew;
static SlopCrewSlot *slop_crew_child;
static size_t slop_ticket;

#ifdef SLOP_CREW_TRACE
extern void slop_crew_trace(const char *, size_t, size_t, const void *, size_t);
#define SL_CREW_EVENT(event, slot) \
    slop_crew_trace(event, (slot)->task.number, (size_t)((slot) - slop_crew->slots), \
                    (slot)->data, (slot)->task.count)
#else
#define SL_CREW_EVENT(event, slot) ((void)0)
#endif

// Kill and reap exactly this child. An already collected PID may have
// been reused. Never signal a process after waitpid reports ECHILD.
static void slop_crew_reap(SlopCrewSlot *s) {
    if (s->pid <= 0) return;
    pid_t rc;
    do { rc = waitpid(s->pid, NULL, WNOHANG); } while (rc < 0 && errno == EINTR);
    if (!rc) {
        kill(s->pid, SIGKILL);
        do { rc = waitpid(s->pid, NULL, 0); } while (rc < 0 && errno == EINTR);
    }
    s->pid = 0;
}

static void slop_crew_close(void) {
    if (slop_crew_child) _Exit(2);
    SlopCrew *p = slop_crew;
    if (!p) return;
    for (size_t i = 0; i < p->workers; ++i) {
        SlopCrewSlot *s = p->slots + i;
        slop_crew_reap(s);
        if (s->fd >= 0) close(s->fd);
        if (s->marks) munmap(s->marks, p->mark_bytes);
        if (s->data) {
            SL_CREW_EVENT("unmap", s);
            munmap(s->data, p->rows * sizeof(SlopCrewRow));
        }
    }
    slop_crew = NULL;
    free(p);
    slop_restore_signals();
}

static inline SlopCrew *slop_crew_get(size_t key) {
    if (slop_interrupt && slop_crew) slop_crew_close();
    return slop_crew && slop_crew->key == key ? slop_crew : NULL;
}

static inline void sl_0N_crew_stop(size_t key) {
    if (slop_crew_get(key)) slop_crew_close();
}

static void slop_team_drop(void *data, size_t i) {
    if (i == 0) sl_0N_crew_stop(((size_t *)data)[0]);
}

static inline SlopCrewSlot *slop_draft(size_t i, size_t stamp) {
    SlopCrew *p = slop_crew;
    if (!stamp || !p || i >= p->workers) return NULL;
    SlopCrewSlot *s = p->slots + i;
    return s->ticket == stamp ? s : NULL;
}

static void slop_draft_drop(void *data, size_t i) {
    if (i != 0) return;
    size_t *ticket = data;
    SlopCrewSlot *s = slop_draft(ticket[0], ticket[1]);
    if (s) {
        SL_CREW_EVENT("discard", s);
        s->ticket = 0;
        s->task.count = 0;
    }
}

// Only std.workers can access these two-word owners. A move transfers
// their existing vector destructor. Clearing the ticket runs it once.
static SlopVec slop_crew_ticket(size_t a, size_t b, void (*drop)(void *, size_t)) {
    size_t *words = slop_zero_array(2, sizeof *words);
    words[0] = a;
    words[1] = b;
#ifdef SLOP_VEC_TRACE
    fputs("vec alloc\n", stderr);
#endif
    return (SlopVec){words, 2, 2, drop};
}

static inline SlopVec sl_0N_crew_owner(void) {
    return slop_crew_ticket(slop_crew->key, 0, slop_team_drop);
}

static bool slop_crew_write(int fd, const void *message, size_t len) {
    ssize_t n;
#ifdef SLOP_CREW_STREAM
    const char *next = message;
    while (len) {
#ifdef MSG_NOSIGNAL
        n = send(fd, next, len, MSG_NOSIGNAL);
#else
        n = send(fd, next, len, 0);
#endif
        if (n < 0 && errno == EINTR && !slop_interrupt) continue;
        if (n <= 0) return false;
        next += n;
        len -= (size_t)n;
    }
    return true;
#else
    do { n = send(fd, message, len, MSG_NOSIGNAL); }
    while (n < 0 && errno == EINTR && !slop_interrupt);
    return n == (ssize_t)len;
#endif
}

static inline size_t sl_0N_crew_start(size_t workers, size_t rows, bool filter) {
    static bool registered;
    slop_parent_only();
    if (slop_crew || slop_workers_active) return EBUSY;
    if (!workers || workers > SLOP_JOB_LIMIT || !rows ||
        rows > PTRDIFF_MAX / sizeof(SlopCrewRow) / workers) return EINVAL;
    if (slop_ticket == SIZE_MAX) return EOVERFLOW;
    if (!registered && atexit(slop_crew_close)) return ENOMEM;
    registered = true;
    int error = slop_watch_signals();
    if (error) return (size_t)error;
    SlopCrew *p = calloc(1, sizeof *p + workers * sizeof(SlopCrewSlot));
    if (!p) { slop_restore_signals(); return ENOMEM; }
    p->key = ++slop_ticket;
    p->workers = workers;
    p->rows = rows;
    p->mark_bytes = filter ? (rows + 7) / 8 : 0;
    for (size_t i = 0; i < workers; ++i) p->slots[i].fd = -1;
    slop_crew = p;
    size_t bytes = rows * sizeof(SlopCrewRow);
#ifdef __linux__
    pid_t parent = getpid();
#endif
    for (size_t i = 0; i < workers; ++i) {
        SlopCrewSlot *s = p->slots + i;
        void *data = mmap(NULL, bytes, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
        if (data == MAP_FAILED) { error = errno; break; }
        s->data = data;
        SL_CREW_EVENT("map", s);
        if (filter) {
            void *marks = mmap(NULL, p->mark_bytes, PROT_READ | PROT_WRITE,
                               MAP_SHARED | MAP_ANONYMOUS, -1, 0);
            if (marks == MAP_FAILED) { error = errno; break; }
            s->marks = marks;
        }
        int sockets[2];
#ifndef SLOP_CREW_STREAM
        if (socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, sockets)) { error = errno; break; }
#else
        if (socketpair(AF_UNIX, SOCK_STREAM, 0, sockets)) { error = errno; break; }
        for (int j = 0; j < 2; ++j) {
            if (fcntl(sockets[j], F_SETFD, FD_CLOEXEC)) { error = errno; break; }
#ifndef MSG_NOSIGNAL
            int on = 1;
            if (setsockopt(sockets[j], SOL_SOCKET, SO_NOSIGPIPE, &on, sizeof on)) { error = errno; break; }
#endif
        }
        if (error) { close(sockets[0]); close(sockets[1]); break; }
#endif
        s->fd = slop_above_stdio(sockets[0]);
        sockets[1] = slop_above_stdio(sockets[1]);
        pid_t pid = s->fd < 0 || sockets[1] < 0 ? -1 : fork();
        if (pid < 0) { error = errno; if (sockets[1] >= 0) close(sockets[1]); break; }
        if (pid == 0) {
            slop_crew_child = s;
            // Fatal checks in a child must bypass the parent's atexit handlers.
            slop_workers_active = true;
#ifdef __linux__
            if (prctl(PR_SET_PDEATHSIG, SIGKILL) || getppid() != parent) _Exit(2);
#endif
            slop_interrupt = 0;
            slop_restore_signals();
            close(s->fd);
            s->fd = sockets[1];
            for (size_t j = 0; j < i; ++j) {
                close(p->slots[j].fd);
                if (munmap(p->slots[j].data, bytes)) _Exit(2);
                if (filter && munmap(p->slots[j].marks, p->mark_bytes)) _Exit(2);
            }
            if (mprotect(data, bytes, PROT_READ) || !slop_crew_write(s->fd, "R", 1)) _Exit(2);
            return SIZE_MAX;
        }
        s->pid = pid;
        close(sockets[1]);
        if (filter && mprotect(s->marks, p->mark_bytes, PROT_READ)) { error = errno; break; }
        char ready;
        ssize_t n;
        do { n = recv(s->fd, &ready, 1, 0); }
        while (n < 0 && errno == EINTR && !slop_interrupt);
        if (n != 1 || ready != 'R' || slop_interrupt) { error = EIO; break; }
    }
    if (error) slop_crew_close();
    return (size_t)error;
}

static inline size_t sl_0N_crew_capacity(size_t key) {
    SlopCrew *p = slop_crew_get(key);
    size_t live = 0;
    if (p) for (size_t i = 0; i < p->workers; ++i) live += p->slots[i].pid > 0;
    return live;
}

static inline bool slop_crew_free(SlopCrewSlot *s) {
    return s->pid > 0 && !s->ticket && !s->pending;
}

static inline size_t sl_0N_crew_available(size_t key) {
    SlopCrew *p = slop_crew_get(key);
    size_t count = 0;
    if (p) for (size_t i = 0; i < p->workers; ++i) count += slop_crew_free(p->slots + i);
    return count;
}

static inline size_t sl_0N_crew_pending(size_t key) {
    SlopCrew *p = slop_crew_get(key);
    return p ? p->issued - p->next : 0;
}

static inline size_t sl_0N_crew_storage(size_t key) {
    SlopCrew *p = slop_crew_get(key);
    return p ? p->workers * (p->rows * sizeof(SlopCrewRow) + p->mark_bytes) : 0;
}

static inline SlopVec sl_0N_crew_reserve(size_t key) {
    SlopCrew *p = slop_crew_get(key);
    if (p && slop_ticket != SIZE_MAX) {
        for (size_t i = 0; i < p->workers; ++i) {
            SlopCrewSlot *s = p->slots + i;
            if (!slop_crew_free(s)) continue;
            if (p->selected && p->receipt[1] == i) p->selected = false;
            s->ticket = ++slop_ticket;
            s->task.count = 0;
            SL_CREW_EVENT("reserve", s);
            return slop_crew_ticket(i, s->ticket, slop_draft_drop);
        }
    }
    return (SlopVec){0};
}

static inline size_t sl_0N_crew_room(size_t i, size_t stamp) {
    SlopCrewSlot *s = slop_draft(i, stamp);
    return s ? slop_crew->rows - s->task.count : 0;
}

static inline bool sl_0N_crew_push(size_t i, size_t stamp, uint32_t tag, size_t value) {
    SlopCrewSlot *s = slop_draft(i, stamp);
    if (!s || s->task.count >= slop_crew->rows) return false;
    s->data[s->task.count++] = (SlopCrewRow){tag, value};
    return true;
}

static inline size_t sl_0N_crew_send(size_t i, size_t stamp) {
    SlopCrewSlot *s = slop_draft(i, stamp);
    if (!s) return SIZE_MAX - 1;
    if (!s->task.count) return SIZE_MAX;
    if (slop_crew->issued >= SIZE_MAX - 2) return SIZE_MAX - 2;
    s->task.number = slop_crew->issued++;
    s->pending = true;
    s->published = false;
    s->ticket = 0;
    SL_CREW_EVENT("send", s);
    if (!slop_crew_write(s->fd, &s->task, sizeof s->task)) slop_crew_reap(s);
    return s->task.number;
}

// Child side. The subsequent receive cannot run until the preceding
// handler has returned and its acknowledgement has left the socket.
static inline Bytes sl_0N_crew_receive(void) {
    SlopCrewSlot *s = slop_crew_child;
    ssize_t n;
#ifdef SLOP_CREW_STREAM
    size_t used = 0;
    while (used < sizeof s->task) {
        n = recv(s->fd, (char *)&s->task + used, sizeof s->task - used, 0);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) _Exit(!n && !used ? 0 : 2);
        used += (size_t)n;
    }
    n = (ssize_t)used;
#else
    do { n = recv(s->fd, &s->task, sizeof s->task, 0); } while (n < 0 && errno == EINTR);
#endif
    if (!n) _Exit(0);
    if (n != sizeof s->task || !s->task.count || s->task.count > slop_crew->rows) _Exit(2);
    SL_CREW_EVENT("receive", s);
    return (Bytes){(const uint8_t *)s->data, s->task.count * sizeof(SlopCrewRow)};
}

static inline size_t sl_0N_crew_number(void) { return slop_crew_child->task.number; }

static inline size_t sl_0N_crew_count(Bytes b) { return b.len / sizeof(SlopCrewRow); }

static inline SlopCrewRow slop_crew_row(Bytes b, size_t i) {
    require(i < sl_0N_crew_count(b), "worker row out of range");
    return ((const SlopCrewRow *)(const void *)b.data)[i];
}

static inline uint32_t sl_0N_crew_tag(Bytes b, size_t i) { return slop_crew_row(b, i).tag; }
static inline size_t sl_0N_crew_value(Bytes b, size_t i) { return slop_crew_row(b, i).value; }

// A filter writes one bit per row. Reset each byte on the first visit,
// even when the earlier occupant of this slot was a longer batch.
static inline void sl_0N_crew_mark(size_t i, bool keep) {
    SlopCrewSlot *s = slop_crew_child;
    require(s && s->marks && i < s->task.count, "invalid worker selection");
    if (!(i % 8)) s->marks[i / 8] = 0;
    if (keep) s->marks[i / 8] |= (uint8_t)(1u << (i % 8));
}

static inline void sl_0N_crew_reply(bool success, size_t value) {
    SlopCrewSlot *s = slop_crew_child;
    SlopPublication message = {s->task.number, success, value};
    if (!slop_crew_write(s->fd, &message, sizeof message)) _Exit(2);
    SL_CREW_EVENT("published", s);
    if (!slop_crew_write(s->fd, "A", 1)) _Exit(2);
    SL_CREW_EVENT("ack", s);
}

static inline bool sl_0N_crew_cancel(size_t key, size_t number) {
    SlopCrew *p = slop_crew_get(key);
    if (p) for (size_t i = 0; i < p->workers; ++i) {
        SlopCrewSlot *s = p->slots + i;
        if (s->pending && s->task.number == number && s->pid > 0) {
            // Retain the socket so wait can drain any packets already sent.
            slop_crew_reap(s);
            return true;
        }
    }
    return false;
}

// Poll only the oldest pending slot. Each sibling can publish and reply
// independently. Its two packets fit on its own otherwise empty socket.
static inline size_t sl_0N_crew_wait(size_t key, size_t timeout) {
    SlopCrew *p = slop_crew_get(key);
    if (!p || p->next == p->issued) return 0;
    p->selected = false;
    size_t index = 0;
    while (index < p->workers &&
           (!p->slots[index].pending || p->slots[index].task.number != p->next)) ++index;
    require(index < p->workers, "missing worker sequence number");
    SlopCrewSlot *s = p->slots + index;
    size_t start = sl_monotonic_ms();
    bool confirmed = false;
    for (;;) {
        if (slop_interrupt) slop_crew_close();
        SlopPublication packet;
#ifdef SLOP_CREW_STREAM
        // Do not consume the ack with the result, even if both are ready.
        ssize_t n;
        if (s->published) n = recv(s->fd, &packet, 1, MSG_DONTWAIT);
        else {
            n = recv(s->fd, (char *)&s->result + s->received, sizeof packet - s->received, MSG_DONTWAIT);
            if (n > 0) {
                s->received += (size_t)n;
                if (s->received < sizeof packet) continue;
                packet = s->result;
                s->received = 0;
                n = sizeof packet;
            }
        }
#else
        ssize_t n = recv(s->fd, &packet, sizeof packet, MSG_DONTWAIT);
#endif
        if (n > 0) {
            if (!s->published && n == sizeof packet && packet.number == p->next && packet.success <= 1) {
                s->result = packet;
                s->published = true;
                continue;
            }
            confirmed = s->published && n == 1 && *(unsigned char *)&packet == 'A';
            break;
        }
        if (n == 0) break;
        if (errno == EINTR) continue;
        if (errno != EAGAIN && errno != EWOULDBLOCK) break;
        size_t elapsed = sl_monotonic_ms() - start;
        if (timeout && elapsed >= timeout) return 4;
        int delay = timeout && timeout - elapsed < 100 ? (int)(timeout - elapsed) : 100;
        struct pollfd poller = {.fd = s->fd, .events = POLLIN};
        if (poll(&poller, 1, delay) < 0 && errno != EINTR) break;
    }
    if (!confirmed) slop_crew_reap(s);
    if (!s->pid) { close(s->fd); s->fd = -1; }
    p->selected = confirmed && s->marks && s->result.success;
    p->receipt[0] = s->task.number;
    p->receipt[1] = index;
    p->receipt[2] = s->task.count;
    p->receipt[3] = s->published ? s->result.success : 0;
    p->receipt[4] = s->published ? s->result.value : 0;
    SL_CREW_EVENT("retire", s);
    s->pending = false;
    ++p->next;
    return confirmed ? 1 : s->published ? 2 : 3;
}

static inline size_t sl_0N_crew_field(size_t i) {
    require(i < 5 && slop_crew, "missing worker receipt");
    return slop_crew->receipt[i];
}

// Only std.workers can see this private loan. It copies selected values
// before returning to the dispatcher, which can then reuse the slot.
static inline Bytes sl_0N_crew_rows(size_t key) {
    SlopCrew *p = slop_crew_get(key);
    if (!p || !p->selected) return (Bytes){0};
    SlopCrewSlot *s = &p->slots[p->receipt[1]];
    return (Bytes){(const uint8_t *)s->data, s->task.count * sizeof(SlopCrewRow)};
}

static inline bool sl_0N_crew_hit(size_t i) {
    SlopCrew *p = slop_crew;
    require(p && p->selected && i < p->receipt[2], "invalid worker result");
    return (p->slots[p->receipt[1]].marks[i / 8] >> (i % 8)) & 1;
}

#undef SL_CREW_EVENT
#undef SLOP_CREW_STREAM
#endif
