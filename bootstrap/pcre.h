#ifndef SLOP_PCRE_H
#define SLOP_PCRE_H

// The native PCRE2-8 ABI uses opaque handles, byte pointers and size_t
// offsets. Resolve the library only on the first availability query or
// compilation. Ordinary regex programs do not need PCRE2 installed.
#if !defined(__wasi__) && !defined(SLOP_WASM_TARGET) && !defined(SLOP_NO_PCRE2)
#define SLOP_PCRE_NATIVE
#include <dlfcn.h>
#include <pthread.h>

typedef struct pcre2_real_code_8 SlopPcreCode;
typedef struct pcre2_real_match_data_8 SlopPcreData;
struct pcre2_real_compile_context_8;
struct pcre2_real_match_context_8;
struct pcre2_real_general_context_8;

static struct {
    void *lib;
    pthread_key_t scratch;
    bool have_key;
    int (*config)(uint32_t, void *);
    SlopPcreCode *(*compile)(const uint8_t *, size_t, uint32_t, int *, size_t *,
                             struct pcre2_real_compile_context_8 *);
    int (*jit_compile)(SlopPcreCode *, uint32_t);
    void (*code_free)(SlopPcreCode *);
    int (*pattern_info)(const SlopPcreCode *, uint32_t, void *);
    int (*get_error_message)(int, uint8_t *, size_t);
    SlopPcreData *(*match_data_create_from_pattern)(const SlopPcreCode *,
                                                  struct pcre2_real_general_context_8 *);
    void (*match_data_free)(SlopPcreData *);
    int (*match)(const SlopPcreCode *, const uint8_t *, size_t, size_t, uint32_t,
                 SlopPcreData *, struct pcre2_real_match_context_8 *);
    size_t *(*get_ovector_pointer)(SlopPcreData *);
} slop_pcre;

static inline void slop_pcre_free_scratch(void *data) {
    slop_pcre.match_data_free(data);
}

static inline void slop_pcre_release_scratch(void) {
    // Workers have joined, so their key destructors have already run.
    // Returning from main does not run the main thread's destructor.
    if (slop_pcre.have_key) {
        void *data = pthread_getspecific(slop_pcre.scratch);
        if (data) slop_pcre_free_scratch(data);
        pthread_key_delete(slop_pcre.scratch);
    }
}

// Only the program thread can probe or compile. A missing library or an
// incomplete implementation must let the program choose a fallback.
static inline bool slop_pcre_open(void) {
    static bool probed;
    if (probed) return slop_pcre.lib != NULL;
    probed = true;
#if defined(__APPLE__)
    const char *name = "libpcre2-8.0.dylib";
#else
    const char *name = "libpcre2-8.so.0";
#endif
    slop_pcre.lib = dlopen(name, RTLD_NOW | RTLD_LOCAL);
    if (!slop_pcre.lib) return false;
#define SLOP_PCRE_LOAD(member, required) do { \
    void *address = dlsym(slop_pcre.lib, "pcre2_" #member "_8"); \
    if ((required) && !address) goto unavailable; \
    _Static_assert(sizeof(slop_pcre.member) == sizeof(address), "unsupported function pointer ABI"); \
    if (address) memcpy(&slop_pcre.member, &address, sizeof address); \
} while (0)
#define SLOP_PCRE_FN(member) SLOP_PCRE_LOAD(member, true)
    SLOP_PCRE_FN(config);
    SLOP_PCRE_FN(compile);
    SLOP_PCRE_FN(code_free);
    SLOP_PCRE_FN(pattern_info);
    SLOP_PCRE_FN(get_error_message);
    SLOP_PCRE_FN(match_data_create_from_pattern);
    SLOP_PCRE_FN(match_data_free);
    SLOP_PCRE_FN(match);
    SLOP_PCRE_FN(get_ovector_pointer);
#ifndef SLOP_NO_PCRE2_JIT
    SLOP_PCRE_LOAD(jit_compile, false);
#endif
#undef SLOP_PCRE_FN
#undef SLOP_PCRE_LOAD
    enum { CONFIG_UNICODE = 9 };
    uint32_t unicode = 0;
    if (slop_pcre.config(CONFIG_UNICODE, &unicode) || !unicode) goto unavailable;
    slop_pcre.have_key = pthread_key_create(&slop_pcre.scratch, slop_pcre_free_scratch) == 0;
    return true;

unavailable:
    dlclose(slop_pcre.lib);
    slop_pcre.lib = NULL;
    return false;
}

static inline SlopPcreCode *slop_pcre_compile(Bytes source, bool fold, bool bytes, size_t *groups,
                                             Bytes *issue) {
    enum {
        CASELESS = 0x08, NEVER_UCP = 0x00000800, NEVER_UTF = 0x00001000,
        UCP = 0x00020000, UTF = 0x00080000, MATCH_INVALID_UTF = 0x04000000,
        BAD_OPTIONS = 117, CAPTURE_COUNT = 4, JIT_COMPLETE = 1
    };
    if (!slop_pcre_open()) return slop_pattern_failure(issue, "PCRE2 unavailable");
    int error;
    size_t where;
    // Forbid (*UTF) and (*UCP) in byte patterns, including on older PCRE2.
    // A byte offset can then point at any octet, even a continuation byte.
    uint32_t options = (bytes ? NEVER_UTF | NEVER_UCP : UTF | UCP) | (fold ? CASELESS : 0);
    uint32_t flags = bytes ? options : options | MATCH_INVALID_UTF;
    SlopPcreCode *code = slop_pcre.compile(source.data, source.len, flags,
                                          &error, &where, NULL);
    // Older libraries cannot search through invalid byte sequences.
    if (!code && !bytes && error == BAD_OPTIONS)
        code = slop_pcre.compile(source.data, source.len, options, &error, &where, NULL);
    if (!code) {
        uint8_t message[192];
        int n = slop_pcre.get_error_message(error, message, sizeof message);
        char reason[256];
        snprintf(reason, sizeof reason, "PCRE2 at byte %zu: %s", where,
                 n < 0 ? "invalid expression" : (const char *)message);
        if (!issue) {
            fprintf(stderr, "%s\n", reason);
            exit(2);
        }
        return slop_pattern_failure(issue, reason);
    }
    uint32_t captures;
    int rc = slop_pcre.pattern_info(code, CAPTURE_COUNT, &captures);
    if (rc) {
        slop_pcre.code_free(code);
        return slop_pattern_failure(issue, "PCRE2 pattern info failed");
    }
    *groups = captures;
    // Compile once before sharing the code. JIT can ignore depth and
    // heap limits and counts match steps differently. Keep expressions
    // with explicit resource limits on the interpreter, along with any
    // pattern or platform that cannot use JIT.
    static const uint8_t limit[] = "(*LIMIT_";
    if (slop_pcre.jit_compile &&
        sl_find_bytes(source, 0, (Bytes){limit, sizeof limit - 1}) == source.len)
        (void)slop_pcre.jit_compile(code, JIT_COMPLETE);
    return code;
}

// A match vector is reusable for any code with no more captures. Keep
// one per worker, growing only as necessary. If pthread keys are exhausted
// the caller owns this single match's temporary data instead.
static inline SlopPcreData *slop_pcre_scratch(const SlopPcreCode *code, size_t groups,
                                            bool *temporary) {
    static _Thread_local size_t capacity;
    SlopPcreData *old = slop_pcre.have_key ? pthread_getspecific(slop_pcre.scratch) : NULL;
    if (old && groups <= capacity) return old;
    SlopPcreData *fresh = slop_pcre.match_data_create_from_pattern(code, NULL);
    require(fresh != NULL, "out of memory");
    if (!slop_pcre.have_key || pthread_setspecific(slop_pcre.scratch, fresh)) {
        *temporary = true;
    } else {
        if (old) slop_pcre.match_data_free(old);
        capacity = groups;
    }
    return fresh;
}

static inline bool slop_pcre_utf8(Bytes s) {
#if defined(__AVX2__)
    if (s.len >= 32 && sl_is_ascii(s)) return true;
#endif
    return sl_utf8_error(s) == s.len;
}

static inline bool slop_pcre_exec(const SlopPcreCode *code, size_t groups, bool bytes,
                                 Bytes s, size_t from, SlopCapture *spans, size_t count) {
    enum { JIT_BADOPTION = -45, JIT_STACKLIMIT = -46, NO_JIT = 0x00002000 };
    bool temporary = false;
    SlopPcreData *data = slop_pcre_scratch(code, groups, &temporary);
    // Search offsets are bytes. Advance a mid-character starting point to
    // the next UTF-8 boundary without manufacturing a new start anchor.
    if (!bytes && from) while (from < s.len && (s.data[from] & 0xc0u) == 0x80u) ++from;
    // Some PCRE2 versions disagree about empty matches at invalid UTF-8
    // boundaries in JIT and interpreted code. Keep the interpreter's
    // behavior on malformed input. Never bypass PCRE2's UTF checks.
    uint32_t options = !bytes && slop_pcre.jit_compile && !slop_pcre_utf8(s) ? NO_JIT : 0;
    int rc = slop_pcre.match(code, s.data, s.len, from, options, data, NULL);
    if (rc == JIT_STACKLIMIT || rc == JIT_BADOPTION)
        rc = slop_pcre.match(code, s.data, s.len, from, NO_JIT, data, NULL);
    if (rc > 0) {
        size_t *offsets = slop_pcre.get_ovector_pointer(data);
        for (size_t i = 0; i < count && i < (size_t)rc; ++i) {
            size_t lo = offsets[2 * i], hi = offsets[2 * i + 1];
            if (lo == SIZE_MAX) continue;  // Optional group did not participate.
            if (lo > hi || hi > s.len) {
                rc = 0;
                break;
            }
            spans[i] = (SlopCapture){lo, hi};
        }
    }
    if (temporary) slop_pcre.match_data_free(data);
    // -1 is no match. Older PCRE2 reports -3..-23 for malformed UTF-8.
    return rc > 0 || rc == -1 || (!bytes && rc <= -3 && rc >= -23);
}

#endif
#endif
