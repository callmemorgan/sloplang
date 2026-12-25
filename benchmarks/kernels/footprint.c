// Usage: footprint INPUT PROGRAM. Run a program with a file as its input and print what it cost as one line of JSON.
// It counts the instructions outside the kernel, including the dynamic loader's, and the program's memory in KiB:
// the peak, and what is mapped when the program exits. The exact map matters, because the kernel only updates the
// peak now and then. For a small program, it can be off by hundreds of KiB.
// Link this statically. The program starts with vfork from this small process, which then can't raise its peak.
#define _GNU_SOURCE
#include <fcntl.h>
#include <linux/perf_event.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ptrace.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>

static void check(int fine, const char *what) {
    if (fine) return;
    perror(what);
    exit(3);
}

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    int input = open(argv[1], O_RDONLY | O_CLOEXEC), nowhere = open("/dev/null", O_WRONLY | O_CLOEXEC);
    check(input >= 0 && nowhere >= 0, "cannot open the input");
    struct perf_event_attr event = {
        .type = PERF_TYPE_HARDWARE, .size = sizeof event, .config = PERF_COUNT_HW_INSTRUCTIONS,
        .disabled = 1, .inherit = 1, .enable_on_exec = 1, .exclude_kernel = 1, .exclude_hv = 1,
        .read_format = PERF_FORMAT_TOTAL_TIME_ENABLED | PERF_FORMAT_TOTAL_TIME_RUNNING};
    int counter = (int)syscall(SYS_perf_event_open, &event, 0, -1, -1, PERF_FLAG_FD_CLOEXEC);
    check(counter >= 0, "cannot count instructions");

    char *arguments[] = {argv[2], NULL};
    pid_t child = vfork();
    check(child >= 0, "cannot start a process");
    if (!child) {
        dup2(input, 0);
        dup2(nowhere, 1);
        dup2(nowhere, 2);
        ptrace(PTRACE_TRACEME, 0, NULL, NULL);
        execv(arguments[0], arguments);
        _exit(127);
    }
    int status;
    check(waitpid(child, &status, 0) == child && WIFSTOPPED(status), "cannot run the program");
    check(!ptrace(PTRACE_SETOPTIONS, child, NULL, PTRACE_O_TRACEEXIT | PTRACE_O_EXITKILL), "cannot follow the program");
    ptrace(PTRACE_CONT, child, NULL, NULL);

    long resident = -1, private = 0;
    struct rusage usage;
    while (wait4(child, &status, 0, &usage) == child && WIFSTOPPED(status)) {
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
    uint64_t count[3];
    check(read(counter, count, sizeof count) == sizeof count, "cannot read the instruction count");
    if (count[1] != count[2] || resident < 0 || !WIFEXITED(status)) {
        fputs(count[1] != count[2] ? "the count covers only part of the run\n" : "the program didn't exit normally\n", stderr);
        return 3;
    }
    // The peak can lag behind the exact size at exit.
    long peak = usage.ru_maxrss > resident ? usage.ru_maxrss : resident;
    printf("{\"start\": %llu, \"memory\": %ld, \"private\": %ld, \"peak\": %ld, \"status\": %d}\n",
           (unsigned long long)count[0], resident, private, peak, WEXITSTATUS(status));
}
