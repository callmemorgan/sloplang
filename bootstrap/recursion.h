#ifndef SLOP_RECURSION_H
#define SLOP_RECURSION_H

// Count live entries into potentially recursive Slop functions. Each
// worker has its own stack. A WASI program uses a single execution thread.
#if defined(__wasi__) || defined(SLOP_WASM_TARGET)
#define SLOP_STACK_LOCAL
#ifndef SLOP_RECURSION_LIMIT
#define SLOP_RECURSION_LIMIT 128
#endif
#else
#define SLOP_STACK_LOCAL _Thread_local
#ifndef SLOP_RECURSION_LIMIT
#define SLOP_RECURSION_LIMIT 512
#endif
#endif
_Static_assert(SLOP_RECURSION_LIMIT > 0, "SLOP_RECURSION_LIMIT must be positive");
static SLOP_STACK_LOCAL size_t slop_stack_depth;

#if defined(__linux__) && defined(_GNU_SOURCE) && (defined(__GNUC__) || defined(__clang__))
#include <pthread.h>

// The frame limit alone is insufficient for large frames or small stacks.
// Cache each downward-growing Linux stack's lower bound. In addition to
// diagnostic space, reserve the largest step seen in this chain. This
// helps with repeated large frames, but cannot predict the first one.
static _Thread_local uintptr_t slop_stack_floor;
static _Thread_local uintptr_t slop_previous_frame, slop_largest_step;
__attribute__((noinline, cold)) static void slop_find_stack_floor(void) {
    slop_stack_floor = 1;
    pthread_attr_t attr;
    if (pthread_getattr_np(pthread_self(), &attr) == 0) {
        void *base;
        size_t size;
        if (pthread_attr_getstack(&attr, &base, &size) == 0)
            slop_stack_floor = (uintptr_t)base + (size < 262144 ? size / 4 : 65536);
        pthread_attr_destroy(&attr);
    }
}
// This must be below the caller's locals even if its wrapper was inlined.
// Reading the stack pointer avoids a call. Elsewhere, use a new frame.
#if defined(__x86_64__) || defined(__aarch64__)
static inline __attribute__((always_inline)) bool slop_stack_space(void) {
    uintptr_t here;
#if defined(__x86_64__)
    __asm__ volatile("mov %%rsp, %0" : "=r"(here));
#else
    __asm__ volatile("mov %0, sp" : "=r"(here));
#endif
#else
__attribute__((noinline)) static bool slop_stack_space(void) {
    uintptr_t here = (uintptr_t)__builtin_frame_address(0);
#endif
    if (__builtin_expect(!slop_stack_floor, 0)) slop_find_stack_floor();
    if (slop_stack_floor == 1) return true;
    if (!slop_stack_depth) slop_largest_step = 0;
    else if (here < slop_previous_frame && slop_previous_frame - here > slop_largest_step)
        slop_largest_step = slop_previous_frame - here;
    slop_previous_frame = here;
    return here > slop_stack_floor && here - slop_stack_floor > slop_largest_step;
}
#else
static inline bool slop_stack_space(void) { return true; }
#endif

static inline void slop_stack_enter(const char *message) {
    require(slop_stack_depth < SLOP_RECURSION_LIMIT && slop_stack_space(), message);
    ++slop_stack_depth;
}
static inline void slop_stack_leave(void) { --slop_stack_depth; }
#undef SLOP_STACK_LOCAL
#endif
