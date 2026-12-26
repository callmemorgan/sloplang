#ifndef SLOP_PROCESS_H
#define SLOP_PROCESS_H

// A command gets a literal argv, an immutable snapshot of stdin and two
// private output pipes. It cannot see a pointer into the Slop caller.
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <sys/ioctl.h>
#include <sys/wait.h>
#include "descriptors.h"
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
// A signal the process inherited as ignored stays ignored, so nohup and
// background jobs keep running and children still inherit SIG_IGN.
// Auto-reaping (SIGCHLD ignored or SA_NOCLDWAIT) is suspended until every
// child is reaped: it would discard the status and free a PID that the
// group cleanup still signals.
// A command runs in its own process group, so the other signals that would end
// this process have to stop it first. They keep their default action until the
// first launch, and are left alone when C code around Slop handles them.
static const int slop_signals[] = {SIGINT, SIGTERM, SIGHUP, SIGCHLD, SIGPIPE,
                                   SIGQUIT, SIGALRM, SIGUSR1, SIGUSR2, SIGXCPU, SIGXFSZ};
enum { SLOP_SIGNAL_COUNT = sizeof slop_signals / sizeof *slop_signals, SLOP_LAUNCH_SIGNALS = 5 };
static struct sigaction slop_previous[SLOP_SIGNAL_COUNT];
static bool slop_replaced[SLOP_SIGNAL_COUNT];
static bool slop_watching;

// A write that has moved some bytes returns their count, not EINTR, and stdio
// then waits to write the rest. An alarm interrupts that wait too. Its own
// signal must not replace the first one, which gives the exit status.
static inline void slop_cancel_signal(int sig) {
    if (sig != SIGALRM || !slop_interrupt) slop_interrupt = sig;
    struct sigaction now;
    if (sig != SIGPIPE && !sigaction(SIGALRM, NULL, &now) &&
        now.sa_handler == slop_cancel_signal) alarm(1);
}

static inline void slop_restore_signals(void) {
    if (slop_interrupt) alarm(0);
    for (int i = SLOP_SIGNAL_COUNT; i--;) {
        if (slop_replaced[i]) sigaction(slop_signals[i], &slop_previous[i], NULL);
        slop_replaced[i] = false;
    }
    slop_watching = false;
    if (slop_interrupt) {
        // Only signals that were not ignored were intercepted.
        int sig = slop_interrupt;
        raise(sig);
        _Exit(128 + sig);
    }
}

static inline int slop_catch_signals(int first, int end) {
    struct sigaction cancel = {.sa_handler = slop_cancel_signal};
    sigemptyset(&cancel.sa_mask);
    for (int i = first; i < end; ++i) {
        // Every launch in a pool or batch shares the same handlers until
        // slop_restore_signals. Leave ignored and foreign handlers alone.
        if (slop_replaced[i]) continue;
        int sig = slop_signals[i];
        struct sigaction now;
        if (sigaction(sig, NULL, &now)) return errno;
        bool ignored = now.sa_handler == SIG_IGN;
        if (sig == SIGCHLD) {
            if (!ignored && !(now.sa_flags & SA_NOCLDWAIT)) continue;
            // Keep notification handlers, their masks and SA_SIGINFO. Only
            // automatic reaping conflicts with collecting the exit status.
            now.sa_flags &= ~SA_NOCLDWAIT;
            if (ignored) now.sa_handler = SIG_DFL;
        } else {
            if (ignored || (i >= SLOP_LAUNCH_SIGNALS && now.sa_handler != SIG_DFL)) continue;
            now = cancel;
        }
        if (sigaction(sig, &now, &slop_previous[i])) return errno;
        slop_replaced[i] = true;
    }
    return 0;
}

static inline int slop_watch_signals(void) {
    slop_parent_only();
    // A live pool owns signal handling across calls. A nested capture or
    // batch must not reset its interruption flag or overwrite its handlers.
    if (slop_watching) return EBUSY;
    slop_watching = true;
    slop_interrupt = 0;
    int error = slop_catch_signals(0, SLOP_LAUNCH_SIGNALS);
    if (error) slop_restore_signals();
    return error;
}

// Keep inherited-directory commands usable on older libc targets.
#ifndef SLOP_HAVE_SPAWN_CHDIR
#if defined(__GLIBC_PREREQ)
#define SLOP_HAVE_SPAWN_CHDIR __GLIBC_PREREQ(2, 29)
#else
#define SLOP_HAVE_SPAWN_CHDIR 1
#endif
#endif

// A file action changes only the child. Build a private PWD entry for
// programs that consult the environment instead of calling getcwd().
static inline int slop_child_directory(posix_spawn_file_actions_t *actions,
                                       Bytes dir, char ***env) {
#if ((defined(__linux__) && defined(_GNU_SOURCE)) || defined(__APPLE__)) && SLOP_HAVE_SPAWN_CHDIR
    if (!dir.len) return EINVAL;
    char *name = slop_path_name(dir);
    if (!name) return errno;
    char *absolute = realpath(name, NULL);
#if defined(__APPLE__) && __MAC_OS_X_VERSION_MIN_REQUIRED >= 260000
    int rc = absolute ? posix_spawn_file_actions_addchdir(actions, absolute) : errno;
#else
    int rc = absolute ? posix_spawn_file_actions_addchdir_np(actions, absolute) : errno;
#endif
    free(name);
    if (rc) { free(absolute); return rc; }

    size_t count = 0;
    if (environ) while (environ[count]) ++count;
    char **copy = calloc(count + 2, sizeof *copy);
    size_t size = strlen(absolute) + 1;
    if (!copy || !(copy[0] = malloc(4 + size))) {
        free(copy);
        free(absolute);
        return ENOMEM;
    }
    memcpy(copy[0], "PWD=", 4);
    memcpy(copy[0] + 4, absolute, size);
    free(absolute);
    size_t n = 1;
    for (size_t i = 0; i < count; ++i) {
        if (strncmp(environ[i], "PWD=", 4)) copy[n++] = environ[i];
    }
    *env = copy;
    return 0;
#else
    (void)actions;
    (void)dir;
    (void)env;
    return ENOTSUP;
#endif
}

// Take one private copy of argv, including the terminating NUL of each
// argument. The serial dispatcher can't change the slots while we copy.
static inline int slop_job_args(Strings args, size_t first, size_t count, char ***out) {
    if (!sl_text_length(args, first)) return EINVAL;
    size_t total = (count + 1) * sizeof(char *);
    for (size_t i = 0; i < count; ++i) {
        size_t len = sl_text_length(args, first + i);
        if (len >= SIZE_MAX - total) return E2BIG;
        total += len + 1;
    }
    char **argv = malloc(total);
    if (!argv) return ENOMEM;
    char *next = (char *)(argv + count + 1);
    for (size_t i = 0; i < count; ++i) {
        size_t len = sl_text_length(args, first + i);
        argv[i] = next;
        if (len) {
            const uint8_t *src = args->slots[first + i].data;
            if (memchr(src, 0, len)) { free(argv); return EINVAL; }
            memcpy(next, src, len);
            next += len;
        }
        *next++ = 0;
    }
    argv[count] = NULL;
    *out = argv;
    return 0;
}

static inline int slop_launch(SlopChild *child, Strings args, size_t first, size_t count,
                              Bytes input, size_t timeout, const Bytes *dir) {
    slop_parent_only();
    if (!count || count > 4096 || first > SIZE_MAX - count) return EINVAL;
    *child = (SlopChild){.fd = {-1, -1}, .timeout = timeout};
    int send[2] = {-1, -1}, copy = -1;
    char **argv;
    int rc = slop_job_args(args, first, count, &argv);
    if (rc) return rc;
    char **env = NULL;
    FILE *source = NULL;
    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attr;
    rc = posix_spawn_file_actions_init(&actions);
    if (rc) { free(argv); return rc; }
    rc = posix_spawnattr_init(&attr);
    if (rc) { posix_spawn_file_actions_destroy(&actions); free(argv); return rc; }
    if (dir) {
        // Never resolve the verifier itself against the restored workspace.
        if (argv[0][0] != '/') { rc = EINVAL; goto done; }
        rc = slop_child_directory(&actions, *dir, &env);
        if (rc) goto done;
    }
    // rg and other tools search their stdin, not a directory, if it is a file.
    if (!input.len) {
        rc = posix_spawn_file_actions_addopen(&actions, 0, "/dev/null", O_RDONLY, 0);
        if (rc) goto done;
    } else {
        source = tmpfile();
        if (!source) { rc = errno; goto done; }
        int file = fileno(source);
        if (file <= 2) {
            // The stream still owns the low descriptor.
            file = copy = fcntl(file, F_DUPFD_CLOEXEC, 3);
            if (file < 0) { rc = errno; goto done; }
        }
        if (fwrite(input.data, 1, input.len, source) != input.len ||
            fseek(source, 0, SEEK_SET)) { rc = EIO; goto done; }
        if ((rc = posix_spawn_file_actions_adddup2(&actions, file, 0)) ||
            (rc = posix_spawn_file_actions_addclose(&actions, file))) goto done;
    }
    for (int i = 0; i < 2; ++i) {
        int fds[2];
#if defined(__linux__) && defined(_GNU_SOURCE)
        if (pipe2(fds, O_CLOEXEC)) { rc = errno; goto done; }
#else
        if (pipe(fds)) { rc = errno; goto done; }
#endif
        child->fd[i] = slop_above_stdio(fds[0]);
        send[i] = slop_above_stdio(fds[1]);
        if (child->fd[i] < 0 || send[i] < 0 ||
            fcntl(child->fd[i], F_SETFL, O_NONBLOCK)) { rc = errno; goto done; }
        // dup2 clears close-on-exec on the standard stream. The original
        // pipe ends can then close at exec without a separate file action.
        if ((rc = posix_spawn_file_actions_adddup2(&actions, send[i], i + 1))) goto done;
#if !defined(__linux__) || !defined(_GNU_SOURCE)
        if (fcntl(child->fd[i], F_SETFD, FD_CLOEXEC)) { rc = errno; goto done; }
        if ((rc = posix_spawn_file_actions_addclose(&actions, send[i]))) goto done;
#endif
    }
    // Group ownership makes a timeout cover descendants that inherit pipes.
    if ((rc = posix_spawnattr_setflags(&attr, POSIX_SPAWN_SETPGROUP)) ||
        (rc = posix_spawnattr_setpgroup(&attr, 0)) ||
        (rc = slop_catch_signals(SLOP_LAUNCH_SIGNALS, SLOP_SIGNAL_COUNT))) goto done;
    child->start = sl_monotonic_ms();
    rc = posix_spawn(&child->pid, argv[0], &actions, &attr, argv, env ? env : environ);
done:
    posix_spawnattr_destroy(&attr);
    posix_spawn_file_actions_destroy(&actions);
    free(argv);
    if (env) { free(env[0]); free(env); }
    if (source) fclose(source);
    if (copy >= 0) close(copy);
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

// Read all that the pipe holds now. A writer that survives its leader could
// refill it forever.
static inline size_t slop_drain_rest(SlopChild *child, int i) {
    int held;
    size_t before, issue, end = child->data[i].len;
    end = ioctl(child->fd[i], FIONREAD, &held) ? SIZE_MAX : end + (size_t)held;
    do {
        before = child->data[i].len;
        issue = slop_drain(child, i);
    } while (!issue && child->data[i].len > before && child->data[i].len < end);
    return issue;
}

static inline bool slop_reap_child(SlopChild *child) {
    int status;
    while (waitpid(child->pid, &status, 0) < 0) {
        if (errno == EINTR) continue;
        child->result = SLOP_CAPTURE + errno;
        return false;
    }
    child->result = (size_t)(WIFEXITED(status) ?
                    WEXITSTATUS(status) : SLOP_SIGNAL + WTERMSIG(status));
    return true;
}

static inline void slop_finish_child(SlopChild *child, size_t forced) {
    // Keep the leader unreaped until its group is stopped so its PID cannot
    // be recycled between observing a crash and cleaning up the other writers.
    kill(-child->pid, SIGKILL);
    if (!slop_reap_child(child)) return;
    for (int i = 0; i < 2 && !forced; ++i) forced = slop_drain_rest(child, i);
    if (forced) child->result = forced;
}

static inline bool slop_child_ready(SlopChild *child, int *delay, bool pooled) {
    size_t issue = slop_drain(child, 0);
    if (!issue) issue = slop_drain(child, 1);
    siginfo_t info = {0};
    int rc = waitid(P_PID, (id_t)child->pid, &info, WEXITED | WNOHANG | WNOWAIT);
    if (rc && errno != EINTR) {
        size_t error = SLOP_CAPTURE + errno;
        if (errno != ECHILD) {
            // Pass only stream errors so the normal cleanup also drains
            // pending bytes before we report the wait error below.
            slop_finish_child(child, issue);
        } else {
            // Someone else reaped the leader. Its PID may already name an
            // unrelated process or group. Keep the bytes and signal nothing.
            for (int i = 0; i < 2 && !issue; ++i) issue = slop_drain_rest(child, i);
        }
        child->result = issue ? issue : error;
        return true;
    }
    if (!rc && info.si_pid) {
        // Whatever a pooled job started may outlive it. Read the rest of its
        // output first: an error or too much of it still stops the group.
        for (int i = 0; i < 2 && pooled && !issue; ++i) issue = slop_drain_rest(child, i);
        if (pooled && !issue) slop_reap_child(child);
        else slop_finish_child(child, issue);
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

// Wait for a bounded batch, servicing every worker's pipes and clock on
// each pass. No pending job or borrowed storage escapes the primitive.
#define SLOP_JOB_LIMIT 32

static inline void slop_await(SlopChild *jobs, size_t count, size_t *elapsed) {
    for (;;) {
        struct pollfd fds[2 * SLOP_JOB_LIMIT];
        nfds_t n = 0;
        int delay = 10;
        for (size_t i = 0; i < count; ++i) {
            SlopChild *job = &jobs[i];
            if (!job->pid) continue;
            if (slop_child_ready(job, &delay, false)) {
                if (elapsed) elapsed[i] = sl_monotonic_ms() - job->start;
                job->pid = 0;
            } else {
                if (job->fd[0] < 0 && job->fd[1] < 0) delay = 1;
                for (int j = 0; j < 2; ++j) fds[n++] = (struct pollfd){job->fd[j], POLLIN, 0};
            }
        }
        if (!n) return;
        if (poll(fds, n, delay) < 0 && errno != EINTR) {
            size_t error = SLOP_CAPTURE + errno;
            for (size_t i = 0; i < count; ++i) {
                if (jobs[i].pid) slop_finish_child(&jobs[i], error);
            }
            return;
        }
    }
}

static inline size_t slop_capture_command(const Bytes *dir, Strings args, size_t count,
                                          Bytes input, Buffer output, Buffer errors, size_t timeout) {
    if (output == errors) return SLOP_LAUNCH + EINVAL;
    sl_buf_clear(output);
    sl_buf_clear(errors);
    int rc = slop_watch_signals();
    if (rc) return SLOP_LAUNCH + rc;
    SlopChild child;
    rc = slop_launch(&child, args, 0, count, input, timeout, dir);
    if (!rc) {
        slop_await(&child, 1, NULL);
        slop_collect(&child, output, errors);
    }
    slop_restore_signals();
    return rc ? SLOP_LAUNCH + (size_t)rc : child.result;
}

static inline size_t sl_0N_proc_capture_for(Strings args, size_t count, Bytes input,
                                        Buffer output, Buffer errors, size_t timeout) {
    return slop_capture_command(NULL, args, count, input, output, errors, timeout);
}

static inline size_t sl_0N_proc_capture_in(Bytes dir, Strings args, size_t count, Bytes input,
                                       Buffer output, Buffer errors, size_t timeout) {
    return slop_capture_command(&dir, args, count, input, output, errors, timeout);
}

// The private ABI uses end offsets into one argument array. A failure to
// launch one job leaves all other results in their original slots. The
// presence bit distinguishes an invalid empty directory from inheritance.
static inline size_t sl_0N_proc_batch_in(Strings args, Words ends, Strings feeds,
                                     Words selected, Strings dirs, size_t timeout,
                                     Words results, Strings output, Strings errors) {
    size_t count = ends->len;
    if (count > SLOP_JOB_LIMIT || ends == results || output == errors ||
        args == output || args == errors || feeds == output || feeds == errors ||
        (selected && (selected->len != count || selected == results ||
                      dirs == output || dirs == errors))) return EINVAL;
    for (size_t i = 0; i < count; ++i) {
        // A trailing empty argument needs no storage. The offsets carry
        // the logical lengths and slop_launch checks each argument count.
        if ((i && ends->data[i] < ends->data[i-1]) ||
            (selected && selected->data[i] > 1)) return EINVAL;
    }
    int rc = slop_watch_signals();
    if (rc) return (size_t)rc;
    SlopChild jobs[SLOP_JOB_LIMIT] = {0};
    size_t elapsed[SLOP_JOB_LIMIT] = {0};
    size_t first = 0;
    for (size_t i = 0; i < count; ++i) {
        size_t end = ends->data[i];
        Bytes dir;
        bool change = selected && selected->data[i];
        if (change) dir = sl_text_get(dirs, i);
        rc = slop_interrupt ? EINTR : slop_launch(&jobs[i], args, first, end - first,
                                                 sl_text_get(feeds, i), timeout,
                                                 change ? &dir : NULL);
        if (rc) {
            jobs[i] = (SlopChild){.fd = {-1, -1}, .result = SLOP_LAUNCH + (size_t)rc};
        }
        first = end;
    }
    slop_await(jobs, count, elapsed);
    slop_restore_signals();
    results->len = 0;
    for (size_t i = 0; i < count; ++i) {
        SlopChild *job = &jobs[i];
        sl_word_push(results, job->result);
        sl_word_push(results, elapsed[i]);
        sl_text_set(output, i, (Bytes){job->data[0].data, job->data[0].len});
        sl_text_set(errors, i, (Bytes){job->data[1].data, job->data[1].len});
        slop_collect(job, NULL, NULL);
    }
    return 0;
}

static inline size_t sl_0N_proc_batch(Strings args, Words ends, Strings feeds, size_t timeout,
                                   Words results, Strings output, Strings errors) {
    return sl_0N_proc_batch_in(args, ends, feeds, NULL, NULL, timeout, results, output, errors);
}

static inline size_t sl_0N_proc_capture(Strings args, size_t count, Bytes input,
                                     Buffer output, Buffer errors) {
    return sl_0N_proc_capture_for(args, count, input, output, errors, 0);
}

#include "process_pool.h"
#endif
