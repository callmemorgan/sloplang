#ifndef SLOP_PROCESS_H
#define SLOP_PROCESS_H

// A command gets a literal argv, an immutable snapshot of stdin and two
// private output pipes. It cannot see a pointer into the Slop caller.
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <sys/wait.h>
extern char **environ;

enum {
    SLOP_SIGNAL = 256, SLOP_LAUNCH = 512, SLOP_CAPTURE = 8192,
    SLOP_TIMEOUT = 16384, SLOP_OUTPUT_LIMIT = 16385,
    SLOP_STREAM_LIMIT = 1024 * 1024
};

typedef struct {
    pid_t pid;
    int fd[2];
    struct SlBuffer data[2];
    size_t start, timeout, result;
} SlopChild;

// Intercept cancellation only while responsible for a child. Reap before
// propagating the signal. Neither the handler nor a child mutates Slop state.
static volatile sig_atomic_t slop_interrupt;
static const int slop_signals[] = {SIGINT, SIGTERM, SIGHUP};
static struct sigaction slop_previous[3];

static inline void slop_cancel_signal(int sig) { slop_interrupt = sig; }

static inline void slop_restore_signals(int count) {
    while (count) {
        --count;
        sigaction(slop_signals[count], &slop_previous[count], NULL);
    }
    if (slop_interrupt) {
        int sig = slop_interrupt;
        raise(sig);
        _Exit(128 + sig);
    }
}

static inline int slop_watch_signals(void) {
    slop_interrupt = 0;
    struct sigaction action = {.sa_handler = slop_cancel_signal};
    sigemptyset(&action.sa_mask);
    for (int i = 0; i < 3; ++i) {
        if (sigaction(slop_signals[i], &action, &slop_previous[i])) {
            int error = errno;
            slop_restore_signals(i);
            return error;
        }
    }
    return 0;
}

static inline int slop_launch(SlopChild *child, Strings args, size_t count,
                              Bytes input, size_t timeout) {
    if (!count || count > 4096) return EINVAL;
    *child = (SlopChild){.fd = {-1, -1}, .timeout = timeout};
    int send[2] = {-1, -1};
    char **argv = slop_zero_array(count + 1, sizeof *argv);
    FILE *source = NULL;
    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attr;
    int rc = posix_spawn_file_actions_init(&actions);
    if (rc) { free(argv); return rc; }
    rc = posix_spawnattr_init(&attr);
    if (rc) { posix_spawn_file_actions_destroy(&actions); free(argv); return rc; }
    for (size_t i = 0; i < count; ++i) {
        Bytes s = sl_text_get(args, i);
        if (sl_contains(s, 0) || (!i && !s.len)) { rc = EINVAL; goto done; }
        argv[i] = malloc(add(s.len, 1));
        if (!argv[i]) { rc = ENOMEM; goto done; }
        if (s.len) memcpy(argv[i], s.data, s.len);
        argv[i][s.len] = 0;
    }
    source = tmpfile();
    if (!source) { rc = errno; goto done; }
    int file = fileno(source);
    if (file <= 2) { rc = EBADF; goto done; }
    if ((input.len && fwrite(input.data, 1, input.len, source) != input.len) ||
        fseek(source, 0, SEEK_SET)) { rc = EIO; goto done; }
    if ((rc = posix_spawn_file_actions_adddup2(&actions, file, 0)) ||
        (rc = posix_spawn_file_actions_addclose(&actions, file))) goto done;
    for (int i = 0; i < 2; ++i) {
        int fds[2];
        if (pipe(fds)) { rc = errno; goto done; }
        child->fd[i] = fds[0];
        send[i] = fds[1];
        if (fds[0] <= 2 || fds[1] <= 2) { rc = EBADF; goto done; }
        if (fcntl(fds[0], F_SETFD, FD_CLOEXEC) ||
            fcntl(fds[0], F_SETFL, O_NONBLOCK)) { rc = errno; goto done; }
        if ((rc = posix_spawn_file_actions_adddup2(&actions, send[i], i + 1)) ||
            (rc = posix_spawn_file_actions_addclose(&actions, send[i]))) goto done;
    }
    // Group ownership makes a timeout cover descendants that inherit pipes.
    if ((rc = posix_spawnattr_setflags(&attr, POSIX_SPAWN_SETPGROUP)) ||
        (rc = posix_spawnattr_setpgroup(&attr, 0))) goto done;
    child->start = sl_monotonic_ms();
    rc = posix_spawn(&child->pid, argv[0], &actions, &attr, argv, environ);
done:
    posix_spawnattr_destroy(&attr);
    posix_spawn_file_actions_destroy(&actions);
    for (size_t i = 0; i < count; ++i) free(argv[i]);
    free(argv);
    if (source) fclose(source);
    for (int i = 0; i < 2; ++i) {
        if (send[i] >= 0) close(send[i]);
        if (rc && child->fd[i] >= 0) close(child->fd[i]);
    }
    return rc;
}

// Drain a bounded amount per tick so even a continuously readable pipe
// cannot starve stderr, timeout checks or cancellation.
static inline size_t slop_drain(SlopChild *child, int i) {
    uint8_t block[8192];
    Buffer dst = &child->data[i];
    for (int pass = 0; child->fd[i] >= 0 && pass < 8; ++pass) {
        ssize_t n = read(child->fd[i], block, sizeof block);
        if (n < 0) {
            if (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK) break;
            return SLOP_CAPTURE + errno;
        }
        if (!n) {
            close(child->fd[i]);
            child->fd[i] = -1;
            break;
        }
        if ((size_t)n > SLOP_STREAM_LIMIT - dst->len) return SLOP_OUTPUT_LIMIT;
        sl_buf_append(dst, (Bytes){block, (size_t)n});
    }
    return 0;
}

static inline void slop_finish_child(SlopChild *child, size_t forced) {
    // Keep the leader unreaped until its group is stopped so its PID cannot
    // be recycled between observing a crash and cleaning up the other writers.
    kill(-child->pid, SIGKILL);
    int status;
    while (waitpid(child->pid, &status, 0) < 0) {
        if (errno == EINTR) continue;
        child->result = SLOP_CAPTURE + errno;
        return;
    }
    if (!forced) {
        for (int i = 0; i < 2 && !forced; ++i) {
            size_t before;
            do {
                before = child->data[i].len;
                forced = slop_drain(child, i);
            } while (!forced && child->data[i].len > before);
        }
    }
    child->result = forced ? forced : (size_t)(WIFEXITED(status) ?
                    WEXITSTATUS(status) : SLOP_SIGNAL + WTERMSIG(status));
}

static inline bool slop_child_ready(SlopChild *child, int *delay) {
    size_t issue = slop_drain(child, 0);
    if (!issue) issue = slop_drain(child, 1);
    siginfo_t info = {0};
    int rc = waitid(P_PID, (id_t)child->pid, &info, WEXITED | WNOHANG | WNOWAIT);
    if (rc && errno != EINTR) {
        child->result = SLOP_CAPTURE + errno;
        return true;
    }
    if (!rc && info.si_pid) {
        slop_finish_child(child, issue);
        return true;
    }
    if (child->timeout) {
        size_t elapsed = sl_monotonic_ms() - child->start;
        if (elapsed >= child->timeout) issue = SLOP_TIMEOUT;
        else if (child->timeout - elapsed < (size_t)*delay) *delay = (int)(child->timeout - elapsed);
    }
    if (issue || slop_interrupt) {
        slop_finish_child(child, issue ? issue : SLOP_CAPTURE + EINTR);
        return true;
    }
    if (child->fd[0] < 0 && child->fd[1] < 0) *delay = 1;
    return false;
}

static inline void slop_collect(SlopChild *child, Buffer output, Buffer errors) {
    for (int i = 0; i < 2; ++i) {
        if (child->fd[i] >= 0) close(child->fd[i]);
        Buffer dst = i ? errors : output;
        if (dst) {
            free(dst->data);
            dst->data = child->data[i].data;
            dst->len = child->data[i].len;
            dst->cap = child->data[i].cap;
        } else free(child->data[i].data);
    }
}

static inline size_t sl_proc_capture_for(Strings args, size_t count, Bytes input,
                                        Buffer output, Buffer errors, size_t timeout) {
    if (output == errors) return SLOP_LAUNCH + EINVAL;
    sl_buf_clear(output);
    sl_buf_clear(errors);
    int rc = slop_watch_signals();
    if (rc) return SLOP_LAUNCH + rc;
    SlopChild child;
    rc = slop_launch(&child, args, count, input, timeout);
    if (!rc) {
        for (;;) {
            int delay = 10;
            if (slop_child_ready(&child, &delay)) break;
            struct pollfd fds[2] = {{child.fd[0], POLLIN, 0}, {child.fd[1], POLLIN, 0}};
            if (poll(fds, 2, delay) < 0 && errno != EINTR) {
                slop_finish_child(&child, SLOP_CAPTURE + errno);
                break;
            }
        }
        slop_collect(&child, output, errors);
    }
    slop_restore_signals(3);
    return rc ? SLOP_LAUNCH + (size_t)rc : child.result;
}

static inline size_t sl_proc_capture(Strings args, size_t count, Bytes input,
                                     Buffer output, Buffer errors) {
    return sl_proc_capture_for(args, count, input, output, errors, 0);
}
#endif
