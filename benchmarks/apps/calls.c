// Usage: calls COMMAND [ARG...]   Count the system calls of a command and everything it starts. Prints one line of JSON: the total and the ten most frequent numbers.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ptrace.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>
int main(int argc, char **argv) {
    static long seen[1024]; long total = 0;
    pid_t child = fork();
    if (!child) { int f = open("/dev/null", O_WRONLY); dup2(f, 1); dup2(f, 2); ptrace(PTRACE_TRACEME, 0, NULL, NULL); raise(SIGSTOP); execvp(argv[1], argv + 1); _exit(127); }
    int status; waitpid(child, &status, 0);
    ptrace(PTRACE_SETOPTIONS, child, NULL, PTRACE_O_TRACESYSGOOD | PTRACE_O_TRACECLONE | PTRACE_O_TRACEFORK | PTRACE_O_TRACEVFORK | PTRACE_O_TRACEEXEC | PTRACE_O_EXITKILL);
    ptrace(PTRACE_SYSCALL, child, NULL, NULL);
    for (;;) {
        pid_t w = waitpid(-1, &status, __WALL);
        if (w < 0) { if (errno == EINTR) continue; break; }
        if (!WIFSTOPPED(status)) continue;
        long signal = 0;
        if (WSTOPSIG(status) == (SIGTRAP | 0x80)) {
            struct __ptrace_syscall_info info;
            if (ptrace(PTRACE_GET_SYSCALL_INFO, w, sizeof info, &info) > 0 && info.op == PTRACE_SYSCALL_INFO_ENTRY) { total++; if (info.entry.nr < 1024) seen[info.entry.nr]++; }
        } else if (status >> 16 == 0 && WSTOPSIG(status) != SIGSTOP && WSTOPSIG(status) != SIGTRAP) signal = WSTOPSIG(status);
        ptrace(PTRACE_SYSCALL, w, NULL, signal);
    }
    printf("{\"total\": %ld", total);
    for (int k = 0; k < 10; k++) { int best = 0; for (int i = 0; i < 1024; i++) if (seen[i] > seen[best]) best = i; if (!seen[best]) break; printf(", \"%d\": %ld", best, seen[best]); seen[best] = 0; }
    puts("}");
}
