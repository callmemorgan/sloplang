#ifndef SLOP_RECURSION_H
#define SLOP_RECURSION_H

#ifdef SLOP_RECURSION_EXIT
#include "fuzz_limits.h"
static inline void slop_require_stack(bool ok, const char *message) {
    if (!ok) slop_fail_limit(SLOP_RECURSION_EXIT, message);
}
#else
#define slop_require_stack require
#endif

// WASI has one execution thread and no pthread stack bounds. Keep its
// counted entries, including when cross-compiling on a supported host.
#if defined(__wasi__) || defined(SLOP_WASM_TARGET)
#define SLOP_STACK_LOCAL
#ifndef SLOP_RECURSION_LIMIT
#define SLOP_RECURSION_LIMIT 128
#endif
#elif (defined(_WIN32) || defined(__APPLE__) || (defined(__linux__) && defined(_GNU_SOURCE))) && \
      (defined(__GNUC__) || defined(__clang__))
#ifdef _WIN32
#include <windows.h>
#else
#include <pthread.h>
#if defined(__linux__) && !defined(__GLIBC__)
#include <sys/resource.h>
#include <sys/syscall.h>
#include <unistd.h>
#endif
#endif

// A frame may be in use before its check runs. Native builds limit each
// frame to 256 KiB and normally leave twice that for the step and diagnostic.
#define SLOP_STACK_RESERVE ((uintptr_t)1 << 19)
#define SLOP_STACK_MOST ((uintptr_t)1 << 30)
#define SLOP_STACK_LOCAL _Thread_local
#define SLOP_STACK_BOUNDS
// The translated-Go driver historically supplied both defines.
#ifdef SLOP_RECURSION_BY_STACK
#undef SLOP_RECURSION_LIMIT
#endif

// The sentinel forces one slow call on the first guarded entry per thread.
// If the system can't tell us the bounds, don't guess how far we can go.
static _Thread_local uintptr_t slop_stack_limit = UINTPTR_MAX;
__attribute__((noinline, cold)) static void slop_stack_check(uintptr_t here, const char *message) {
    if (slop_stack_limit == UINTPTR_MAX) {
        uintptr_t low;
        size_t size;
#ifdef _WIN32
        ULONG_PTR bottom, top;
        GetCurrentThreadStackLimits(&bottom, &top);
        require(top > bottom, message);
        low = bottom;
        size = top - bottom;
#elif defined(__APPLE__)
        uintptr_t top = (uintptr_t)pthread_get_stackaddr_np(pthread_self());
        size = pthread_get_stacksize_np(pthread_self());
        require(size && top >= size, message);
        low = top - size;
#else
        pthread_attr_t attr;
        void *base;
        require(pthread_getattr_np(pthread_self(), &attr) == 0, message);
        int status = pthread_attr_getstack(&attr, &base, &size);
        pthread_attr_destroy(&attr);
        require(status == 0 && size, message);
        low = (uintptr_t)base;
#ifndef __GLIBC__
        // musl reports the mapped part of the main stack. Only that stack
        // grows down to RLIMIT_STACK. A worker has a fixed pthread mapping.
        struct rlimit limit;
        if (syscall(SYS_gettid) == getpid() && getrlimit(RLIMIT_STACK, &limit) == 0 && limit.rlim_cur > size) {
            size_t full = limit.rlim_cur < SLOP_STACK_MOST ? (size_t)limit.rlim_cur : SLOP_STACK_MOST;
            if (full > size && full - size <= low) {
                low -= full - size;
                size = full;
            }
        }
#endif
#endif
        require(here >= low && here - low < size, message);
        low += size / 4 < SLOP_STACK_RESERVE ? size / 4 : SLOP_STACK_RESERVE;
        if (here > SLOP_STACK_MOST && low < here - SLOP_STACK_MOST) low = here - SLOP_STACK_MOST;
        slop_stack_limit = low;
    }
    slop_require_stack(here > slop_stack_limit, message);
}

#if defined(__x86_64__) || defined(__i386__) || defined(__aarch64__) || defined(__arm__) || defined(__riscv)
static inline __attribute__((always_inline)) uintptr_t slop_stack_pointer(void) {
    uintptr_t here;
#if defined(__x86_64__)
    __asm__ volatile("mov %%rsp, %0" : "=r"(here));
#elif defined(__i386__)
    __asm__ volatile("mov %%esp, %0" : "=r"(here));
#elif defined(__riscv)
    __asm__ volatile("mv %0, sp" : "=r"(here));
#else
    __asm__ volatile("mov %0, sp" : "=r"(here));
#endif
    return here;
}
#else
// Take a new frame below the caller's locals.
__attribute__((noinline)) static uintptr_t slop_stack_pointer(void) {
    return (uintptr_t)__builtin_frame_address(0);
}
#endif
#else
#define SLOP_STACK_LOCAL _Thread_local
#ifndef SLOP_RECURSION_LIMIT
#define SLOP_RECURSION_LIMIT 512
#endif
#endif

#ifdef SLOP_RECURSION_LIMIT
_Static_assert(SLOP_RECURSION_LIMIT > 0, "SLOP_RECURSION_LIMIT must be positive");
static SLOP_STACK_LOCAL size_t slop_stack_depth;
#endif

static inline void slop_stack_enter(const char *message) {
#ifdef SLOP_STACK_BOUNDS
    uintptr_t here = slop_stack_pointer();
    if (__builtin_expect(here <= slop_stack_limit, 0)) slop_stack_check(here, message);
#endif
#ifdef SLOP_RECURSION_LIMIT
    slop_require_stack(slop_stack_depth < SLOP_RECURSION_LIMIT, message);
    ++slop_stack_depth;
#endif
}

static inline void slop_stack_leave(void) {
#ifdef SLOP_RECURSION_LIMIT
    --slop_stack_depth;
#else
    // Also stop a raw C build without -fno-optimize-sibling-calls from
    // turning the guarded call into a loop. Emits no machine instruction.
    __asm__ volatile("");
#endif
}
#undef SLOP_STACK_LOCAL
#undef slop_require_stack
#endif
