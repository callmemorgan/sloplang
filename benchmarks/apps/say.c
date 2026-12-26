// Prints its arguments, one line per run, without any C library: a child process that costs next to nothing itself.
// "say -" copies its input instead.
static long call(long n, long a, long b, long c) { long r; __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c) : "rcx", "r11", "memory"); return r; }
__attribute__((used)) void begin(long *sp) {
    static char out[1 << 17]; long argc = sp[0], n = 0; char **argv = (char **)(sp + 1);
    if (argc == 2 && argv[1][0] == '-' && !argv[1][1]) { while ((n = call(0, 0, (long)out, sizeof out)) > 0) call(1, 1, (long)out, n); call(231, 0, 0, 0); }
    for (long i = 1; i < argc; i++) { for (char *p = argv[i]; *p; p++) out[n++] = *p; out[n++] = i + 1 < argc ? ' ' : '\n'; }
    call(1, 1, (long)out, n); call(231, 0, 0, 0);
}
__asm__(".globl _start\n_start: mov %rsp, %rdi\n and $-16, %rsp\n call begin\n");
