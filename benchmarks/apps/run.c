// Usage: run INPUT OUTPUT ERRORS COMMAND [ARG...]   Run a command and print one line of JSON about what it cost:
// user-space instructions of all its processes and threads, CPU seconds outside and inside the kernel, the largest memory
// of one process, and what the command itself had mapped when it exited (KiB, exact). Link it statically.
#define _GNU_SOURCE
#include <fcntl.h>
#include <linux/perf_event.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/prctl.h>
#include <sys/ptrace.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>
static void check(int fine, const char *what) { if (!fine) { perror(what); exit(3); } }
int main(int argc, char **argv) {
    if (argc < 5) return 2;
    prctl(PR_SET_CHILD_SUBREAPER, 1);
    int in = open(argv[1], O_RDONLY | O_CLOEXEC), out = open(argv[2], O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644), err = open(argv[3], O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
    check(in >= 0 && out >= 0 && err >= 0, "cannot open a file");
    struct perf_event_attr e = {.type = PERF_TYPE_HARDWARE, .size = sizeof e, .config = PERF_COUNT_HW_INSTRUCTIONS, .disabled = 1, .inherit = 1, .enable_on_exec = 1,
        .exclude_kernel = 1, .exclude_hv = 1, .read_format = PERF_FORMAT_TOTAL_TIME_ENABLED | PERF_FORMAT_TOTAL_TIME_RUNNING};
    int counter = (int)syscall(SYS_perf_event_open, &e, 0, -1, -1, PERF_FLAG_FD_CLOEXEC);
    check(counter >= 0, "cannot count instructions");
    pid_t child = vfork();
    check(child >= 0, "cannot start a process");
    if (!child) { dup2(in, 0); dup2(out, 1); dup2(err, 2); ptrace(PTRACE_TRACEME, 0, NULL, NULL); execvp(argv[4], argv + 4); _exit(127); }
    int status, last = 0;
    check(waitpid(child, &status, 0) == child && WIFSTOPPED(status), "cannot run the program");
    check(!ptrace(PTRACE_SETOPTIONS, child, NULL, PTRACE_O_TRACEEXIT | PTRACE_O_EXITKILL), "cannot follow the program");
    ptrace(PTRACE_CONT, child, NULL, NULL);
    long resident = -1, private = 0;
    struct rusage u = {0}, all;
    for (;;) {
        struct rusage now;
        pid_t w = wait4(-1, &status, __WALL, &now);
        if (w < 0) break;
        if (w != child) continue;
        if (!WIFSTOPPED(status)) { last = status; u = now; continue; }
        long signal = WSTOPSIG(status) == SIGTRAP ? 0 : WSTOPSIG(status);
        if (status >> 8 == (SIGTRAP | PTRACE_EVENT_EXIT << 8)) {
            char path[64], line[256];
            snprintf(path, sizeof path, "/proc/%d/smaps_rollup", (int)child);
            FILE *map = fopen(path, "re");
            check(map != NULL, "cannot read the program's memory map");
            while (fgets(line, sizeof line, map)) {
                long size;
                if (sscanf(line, "Rss: %ld", &size) == 1) resident = size;
                if (sscanf(line, "Private_Clean: %ld", &size) == 1 || sscanf(line, "Private_Dirty: %ld", &size) == 1) private += size;
            }
            fclose(map);
        }
        ptrace(PTRACE_CONT, child, NULL, signal);
    }
    uint64_t n[3];
    check(read(counter, n, sizeof n) == sizeof n, "cannot read the instruction count");
    getrusage(RUSAGE_CHILDREN, &all);
    long peak = u.ru_maxrss > resident ? u.ru_maxrss : resident;
    printf("{\"instructions\": %.0f, \"counted\": %.4f, \"user\": %ld.%06ld, \"system\": %ld.%06ld, \"peak\": %ld, \"exit\": %ld, \"private\": %ld, \"status\": %d}\n",
           n[2] ? (double)n[0] * n[1] / n[2] : 0.0, n[1] ? (double)n[2] / n[1] : 0.0, (long)all.ru_utime.tv_sec, (long)all.ru_utime.tv_usec, (long)all.ru_stime.tv_sec, (long)all.ru_stime.tv_usec,
           peak, resident, private, WIFEXITED(last) ? WEXITSTATUS(last) : 128 + WTERMSIG(last));
}
