// Let a program with several versions of a function pick one while it runs.
#ifndef SLOP_VERSIONS_H
#define SLOP_VERSIONS_H
#if defined(__x86_64__) && !defined(__AVX2__) && __STDC_HOSTED__ && (defined(__GNUC__) || defined(__clang__))
#include <cpuid.h>

// Leave out FMA, which would round some floating-point results differently.
// GCC saves on a function that runs only once, unless it is marked as hot.
#define SLOP_AVX2 static __attribute__((unused, hot, target("avx2")))
// In a shorter loop, SIMD saves less than the call costs.
#define SLOP_LONG_LOOP(steps) ((steps) >= 128 && slop_avx2)

// __builtin_cpu_supports does not link with every C library.
static bool slop_avx2;
__attribute__((constructor)) static void slop_find_avx2(void) {
    unsigned a, b, c, d, low, high;
    const unsigned needed = bit_OSXSAVE | bit_AVX;
    if (!__get_cpuid(1, &a, &b, &c, &d) || (c & needed) != needed) return;
    // The operating system has to save the wide registers too.
    __asm__("xgetbv" : "=a"(low), "=d"(high) : "c"(0));
    if ((low & 6) != 6 || !__get_cpuid_count(7, 0, &a, &b, &c, &d)) return;
    slop_avx2 = b & bit_AVX2;
}
#endif
#endif
