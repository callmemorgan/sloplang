// Decide whether RISC-V vectors are always there, worth asking Linux about, or out of reach.
#ifndef SLOP_RVV_H
#define SLOP_RVV_H

// SLOP_RVV goes in front of a function with vector instructions. Call one only
// after slop_has_rvv() says yes. Without SLOP_RVV there are no such functions.
#if __riscv_v_min_vlen >= 128 && __riscv_v_elen >= 64 && __riscv_v_intrinsic >= 12000
// The program only runs on processors with vectors, so there is nothing to ask.
#include <riscv_vector.h>
#define SLOP_RVV __attribute__((always_inline)) static inline
static inline bool slop_has_rvv(void) { return true; }

// GCC 13 and Clang 18 refuse the header here. Checked machine code can't hold
// vectors or ask Linux. Zig always defines __riscv_v_intrinsic, so it proves nothing.
#elif defined(__linux__) && __riscv_xlen == 64 && !defined(__riscv_vector) && \
    (__clang_major__ >= 19 || (!defined(__clang__) && __GNUC__ >= 14)) && \
    !defined(SLOP_VERIFIED_LIBRARY) && !defined(SLOP_VERIFIED_COMMAND)
#include <riscv_vector.h>
#include <stdatomic.h>
#define SLOP_RVV_DISPATCH
// Keep these out of their callers, where a vector instruction could run before
// the answer. In GCC, noipa also hides them from every other optimization.
#ifdef __clang__
#define SLOP_RVV __attribute__((target("arch=+v"), noinline)) static
#else
#define SLOP_RVV __attribute__((target("arch=+v"), noipa)) static
#endif

// Without libc, which may not know these calls and would change errno.
static inline long slop_rvv_ask(long number, long first, long second) {
    register long a0 __asm__("a0") = first;
    register long a1 __asm__("a1") = second;
    register long a2 __asm__("a2") = 0;
    register long a3 __asm__("a3") = 0;
    register long a4 __asm__("a4") = 0;
    register long a7 __asm__("a7") = number;
    __asm__ volatile("ecall" : "+r"(a0) : "r"(a1), "r"(a2), "r"(a3), "r"(a4), "r"(a7) : "memory");
    return a0;
}

// 0 before the first answer, then 1 for no and 2 for yes. Threads that ask at the same time store the same one.
static atomic_int slop_rvv_answer;
__attribute__((noinline, cold)) static bool slop_rvv_probe(void) {
    enum { HWPROBE = 258, IMA_EXT_0 = 4, IMA_V = 1 << 2, PRCTL = 167, V_GET_CONTROL = 70, CURRENT = 3, OFF = 1 };
    // This asks about all processors that are online. An older Linux returns an error.
    struct { int64_t key; uint64_t value; } pair = {IMA_EXT_0, 0};
    bool yes = !slop_rvv_ask(HWPROBE, (long)&pair, 1) && pair.key == IMA_EXT_0 && (pair.value & IMA_V);
    // Linux can also turn vectors off for one process, and doesn't say so above. QEMU has no answer to this.
    if (yes) {
        long control = slop_rvv_ask(PRCTL, V_GET_CONTROL, 0);
        yes = control < 0 || (control & CURRENT) != OFF;
    }
    atomic_store_explicit(&slop_rvv_answer, yes ? 2 : 1, memory_order_relaxed);
    return yes;
}

static inline bool slop_has_rvv(void) {
    int answer = atomic_load_explicit(&slop_rvv_answer, memory_order_relaxed);
    return answer ? answer == 2 : slop_rvv_probe();
}
#endif
#endif
