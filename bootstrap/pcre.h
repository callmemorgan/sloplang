#ifndef SLOP_PCRE_H
#define SLOP_PCRE_H

// The native PCRE2-8 ABI uses opaque handles, byte pointers and size_t
// offsets. Resolve the library only on the first availability query or
// compilation. Ordinary regex programs do not need PCRE2 installed.
#if !defined(__wasi__) && !defined(SLOP_WASM_TARGET) && !defined(SLOP_NO_PCRE2)
#define SLOP_PCRE_NATIVE
#ifndef _WIN32
#include <dlfcn.h>
#endif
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
    int (*dfa_match)(const SlopPcreCode *, const uint8_t *, size_t, size_t, uint32_t,
                     SlopPcreData *, struct pcre2_real_match_context_8 *, int *, size_t);
    struct pcre2_real_match_context_8 *(*match_context_create)(
        struct pcre2_real_general_context_8 *);
    void (*match_context_free)(struct pcre2_real_match_context_8 *);
    int (*set_match_limit)(struct pcre2_real_match_context_8 *, uint32_t);
    int (*set_depth_limit)(struct pcre2_real_match_context_8 *, uint32_t);
} slop_pcre;

// What it takes to compile a pattern again for pcre2_dfa_match. Few
// patterns ever need that, and the first to need it may be in a worker.
typedef struct SlopPcreSpare {
    struct SlopPcreSpare *next;
    const SlopPcreCode *code;  // Only compared, never read.
    SlopPcreCode *dfa;
    uint32_t options;
    bool tried;
    size_t len;
    uint8_t source[];
} SlopPcreSpare;
static SlopPcreSpare *slop_pcre_spares;
static pthread_mutex_t slop_pcre_spares_lock = PTHREAD_MUTEX_INITIALIZER;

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
    while (slop_pcre_spares) {
        SlopPcreSpare *spare = slop_pcre_spares;
        slop_pcre_spares = spare->next;
        if (spare->dfa) slop_pcre.code_free(spare->dfa);
        free(spare);
    }
}

// Only the program thread can probe or compile. A missing library or an
// incomplete implementation must let the program choose a fallback.
static inline bool slop_pcre_open(void) {
    static bool probed;
    if (probed) return slop_pcre.lib != NULL;
    probed = true;
#ifdef _WIN32
    slop_pcre.lib = slop_win_library((const char *const[]){"pcre2-8.dll", "libpcre2-8.dll", "libpcre2-8-0.dll", NULL});
#else
#if defined(__APPLE__)
    const char *name = "libpcre2-8.0.dylib";
#else
    const char *name = "libpcre2-8.so.0";
#endif
    slop_pcre.lib = dlopen(name, RTLD_NOW | RTLD_LOCAL);
#endif
#if defined(__APPLE__) && defined(__aarch64__)
    if (!slop_pcre.lib)
        slop_pcre.lib = dlopen("/opt/homebrew/opt/pcre2/lib/libpcre2-8.0.dylib", RTLD_NOW | RTLD_LOCAL);
#endif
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
    SLOP_PCRE_LOAD(dfa_match, false);
    SLOP_PCRE_LOAD(match_context_create, false);
    SLOP_PCRE_LOAD(match_context_free, false);
    SLOP_PCRE_LOAD(set_match_limit, false);
    SLOP_PCRE_LOAD(set_depth_limit, false);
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

// A forward assertion can inspect arbitrary bytes beyond the reported end.
// PCRE2 exposes a lookbehind bound, but no corresponding lookahead bound.
// Include conditionals, (*pla:...) and non-atomic assertions, and \K resets.
// A quoted or escaped spelling can conservatively disable JIT too.
static inline bool slop_pcre_probes_ahead(Bytes s) {
    for (size_t i = 1; i < s.len; ++i) {
        if (s.data[i-1] == '\\' && s.data[i] == 'K') return true;
        if (s.data[i-1] != '(') continue;
        if (s.data[i] == '*') return true;
        if (s.data[i] == '?' && i + 1 < s.len && strchr("=!(*", s.data[i+1])) return true;
    }
    return false;
}

// Report whether the code was JIT-compiled, and its longest lookbehind in
// characters, or UINT32_MAX when the library cannot say. PCRE2 keeps that
// length within 16 bits. A spare bit marks a pattern that may contain \G.
enum { SLOP_PCRE_START_ANCHOR = 1 << 30 };
static inline SlopPcreCode *slop_pcre_compile(Bytes source, bool fold, bool bytes, size_t *groups,
                                             bool *jit, uint32_t *lookbehind, Bytes *issue) {
    enum {
        CASELESS = 0x08, NEVER_UCP = 0x00000800, NEVER_UTF = 0x00001000,
        UCP = 0x00020000, UTF = 0x00080000, MATCH_INVALID_UTF = 0x04000000,
        BAD_OPTIONS = 117, CAPTURE_COUNT = 4, JIT_SIZE = 10, MAX_LOOKBEHIND = 15,
        JIT_COMPLETE = 1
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
            slop_parent_only();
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
    uint32_t behind;
    *lookbehind = slop_pcre.pattern_info(code, MAX_LOOKBEHIND, &behind) ? UINT32_MAX : behind;
    static const uint8_t anchor[] = "\\G";
    if (sl_find_bytes(source, 0, (Bytes){anchor, sizeof anchor - 1}) != source.len)
        *lookbehind |= SLOP_PCRE_START_ANCHOR;
    // Compile once before sharing the code. JIT can ignore depth and
    // heap limits and counts match steps differently. Keep expressions
    // with explicit resource limits on the interpreter, along with any
    // pattern or platform that cannot use JIT.
    static const uint8_t limit[] = "(*LIMIT_";
    size_t size = 0;
    *jit = slop_pcre.jit_compile && (bytes || !slop_pcre_probes_ahead(source)) &&
           sl_find_bytes(source, 0, (Bytes){limit, sizeof limit - 1}) == source.len &&
           slop_pcre.jit_compile(code, JIT_COMPLETE) == 0 &&
           slop_pcre.pattern_info(code, JIT_SIZE, &size) == 0 && size;
    if (slop_pcre.dfa_match && slop_pcre.match_context_create && slop_pcre.match_context_free &&
        slop_pcre.set_match_limit && slop_pcre.set_depth_limit) {
        SlopPcreSpare *spare = malloc(add(sizeof *spare, source.len));
        if (!spare) slop_pcre.code_free(code);
        require(spare != NULL, "out of memory");
        *spare = (SlopPcreSpare){.code = code, .options = options, .len = source.len};
        if (source.len) memcpy(spare->source, source.data, source.len);
        pthread_mutex_lock(&slop_pcre_spares_lock);
        spare->next = slop_pcre_spares;
        slop_pcre_spares = spare;
        pthread_mutex_unlock(&slop_pcre_spares_lock);
    }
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

// Is s[lo..hi) valid UTF-8, counting a character that starts before hi
// but ends after it as valid? The caller chooses where the window ends.
static inline bool slop_pcre_utf8(Bytes s, size_t lo, size_t hi) {
    size_t end = s.len - hi > 3 ? hi + 3 : s.len;
    Bytes window = {s.data + lo, end - lo};
#if defined(__AVX2__)
    if (window.len >= 32 && sl_is_ascii(window)) return true;
#elif defined(SLOP_RVV)
    if (window.len >= 32 && slop_has_rvv() && sl_is_ascii(window)) return true;
#endif
    return lo + sl_utf8_error(window) >= hi;
}

// A UTF-8 continuation byte alone does not identify a newline. Treating
// every é as U+2029 forces the interpreter to rescan long runs of text.
static inline bool slop_pcre_newline(Bytes s, size_t end) {
    uint8_t c = s.data[end-1];
    return !c || (c >= '\n' && c <= '\r') ||
           (c == 0x85 && end >= 2 && s.data[end-2] == 0xc2) ||
           ((c == 0xa8 || c == 0xa9) && end >= 3 && s.data[end-2] == 0x80 && s.data[end-3] == 0xe2);
}

// On every call the interpreter checks UTF-8 from the search offset to the
// end of the subject, even if the match is nearby. Try a short prefix first.
// A hard partial match reports that the search reached the prefix's end, and
// so might a match ending there. Otherwise later bytes cannot matter.
static inline int slop_pcre_interpret(const SlopPcreCode *code, Bytes s, size_t from,
                                      SlopPcreData *data) {
    enum { ALL_OPTIONS = 0, MATCH_INVALID_UTF = 0x04000000, PARTIAL_HARD = 0x20, PARTIAL = -2 };
    // Keep the prefixes to a fraction of the subject, so that a search which
    // finds nothing costs little more than one full pass.
    size_t first = 256, most = (s.len - from) / 8;
    uint32_t options = 0;
    // An older library finds nothing if any later byte is malformed. Keep that.
    if (first < most && (slop_pcre.pattern_info(code, ALL_OPTIONS, &options) ||
                         !(options & MATCH_INVALID_UTF))) most = 0;
    for (size_t n = first; n < most; n *= 4) {
        size_t end = from + n;
        // Multiline ^ never matches at the end of a prefix, and PCRE2 does not
        // report that as partial. Stop where ^ cannot match in the subject.
        while (end > from && ((s.data[end] & 0xc0u) == 0x80u ||
                              slop_pcre_newline(s, end))) --end;
        // A full search is cheap here. Its check ends at the malformed byte.
        if (sl_utf8_error((Bytes){s.data + from, end - from}) != end - from) break;
        int rc = slop_pcre.match(code, s.data, end, from, PARTIAL_HARD, data, NULL);
        if (rc > 0 && slop_pcre.get_ovector_pointer(data)[1] < end) return rc;
        if (rc < PARTIAL) break;
    }
    return slop_pcre.match(code, s.data, s.len, from, 0, data, NULL);
}

// An atomic group and a possessive repeat keep a single way to match, and
// pcre2_dfa_match can keep a different one. Their + can follow a repeat
// after (?x) space, a comment or \E. Settings and verbs start with (*.
// PCRE2 disagrees with itself about \X inside a row of flag emoji.
// A false alarm only means that the pattern gets no second chance.
static inline bool slop_pcre_atomic(Bytes s) {
    for (size_t i = 1; i < s.len; ++i) {
        uint8_t before = s.data[i-1], c = s.data[i];
        if (before == '\\' && (c == 'E' || c == 'X')) return true;
        if (c == '+' && strchr("*+?", before)) return true;
        if (c == '+' && before == '}' && i > 1 && strchr("0123456789, \t", s.data[i-2]))
            return true;
        if (before != '(') continue;
        if (c == '*') return true;
        for (size_t k = i + 1; c == '?' && k < s.len; ++k) {
            if (strchr("x>#", s.data[k])) return true;
            if (!strchr("^-", s.data[k]) && (uint8_t)((s.data[k] | 32) - 'a') > 25) break;
        }
    }
    return false;
}

static inline const SlopPcreCode *slop_pcre_dfa_code(const SlopPcreCode *code) {
    pthread_mutex_lock(&slop_pcre_spares_lock);
    SlopPcreSpare *spare = slop_pcre_spares;
    while (spare && spare->code != code) spare = spare->next;
    if (spare && !spare->tried) {
        spare->tried = true;
        int error;
        size_t where;
        // Without MATCH_INVALID_UTF, which pcre2_dfa_match refuses.
        if (!slop_pcre_atomic((Bytes){spare->source, spare->len}))
            spare->dfa = slop_pcre.compile(spare->source, spare->len, spare->options,
                                           &error, &where, NULL);
    }
    pthread_mutex_unlock(&slop_pcre_spares_lock);
    return spare ? spare->dfa : NULL;
}

// Answer a search that used up its steps going back over the subject.
// pcre2_dfa_match goes forward only, following every way to match at once.
// It finds the same start as Perl's rules, or no match, but not always the
// same end, and no captures. It stops at whatever would break this, such as
// \K and backreferences. Return what the ordinary matcher would, or 0.
#if defined(__GNUC__) || defined(__clang__)
__attribute__((noinline, cold))
#endif
static int slop_pcre_retry(const SlopPcreCode *code, bool bytes, bool jit, Bytes s, size_t from,
                           SlopPcreData *data) {
    enum { ALL_OPTIONS = 0, NOMATCH = -1, JIT_STACKLIMIT = -46, DEPTHLIMIT = -53,
           NO_UTF_CHECK = 0x40000000, MOST_STATES = 8192, DEPTH = 200 };
    // Check all of it. PCRE2 checks only as far back as the longest
    // lookbehind and then takes \b there for the start of the subject.
    if (!bytes && sl_utf8_error(s) != s.len) return 0;
    const SlopPcreCode *dfa = slop_pcre_dfa_code(code);
    uint32_t options;
    if (!dfa || slop_pcre.pattern_info(dfa, ALL_OPTIONS, &options)) return 0;
    // Every start takes a pass over the rest, unless the pattern is anchored.
    // Each character then compares the states in pairs, and x+ adds a state
    // for every x. Bound the work to a few seconds at the very worst with
    // fewer states for a long subject. A name of 255 letters fits.
    double n = (double)(s.len - from) + 1, passes = options & 0x80000000u ? 1 : n / 2;
    size_t states = MOST_STATES;
    while (passes * n * (double)states * (double)states > 0x1p35) --states;
    size_t cells = 2 + 6 * states;
    int *space = malloc(cells * sizeof *space);
    struct pcre2_real_match_context_8 *context = slop_pcre.match_context_create(NULL);
    require(space && context, "out of memory");
    // An assertion or a recursion takes a pass of its own, with up to 166
    // states whatever the size of the workspace. Allow none at first. A
    // pattern that needs them gets far fewer passes.
    slop_pcre.set_match_limit(context, (uint32_t)(0x1p27 / n));
    slop_pcre.set_depth_limit(context, 0);
    int rc = slop_pcre.dfa_match(dfa, s.data, s.len, from, NO_UTF_CHECK, data, context,
                                 space, cells);
    if (rc == DEPTHLIMIT) {
        slop_pcre.set_match_limit(context, (uint32_t)(0x1p21 / n));
        slop_pcre.set_depth_limit(context, DEPTH);
        rc = slop_pcre.dfa_match(dfa, s.data, s.len, from, NO_UTF_CHECK, data, context,
                                 space, cells);
    }
    slop_pcre.match_context_free(context);
    free(space);
    if (rc < 0) return rc == NOMATCH ? rc : 0;
    size_t start = slop_pcre.get_ovector_pointer(data)[0];
    // Another search can only help past the starts that used up the steps.
    if (start == from) return 0;
    // The interpreter always makes that partial check for MATCH_INVALID_UTF,
    // so give it the second form of the pattern.
    rc = slop_pcre.match(jit ? code : dfa, s.data, s.len, start, NO_UTF_CHECK, data, NULL);
    if (rc == JIT_STACKLIMIT)
        rc = slop_pcre.match(dfa, s.data, s.len, start, NO_UTF_CHECK, data, NULL);
    return rc > 0 && slop_pcre.get_ovector_pointer(data)[0] == start ? rc : 0;
}

static inline bool slop_pcre_exec(const SlopPcreCode *code, size_t groups, bool bytes, bool jit,
                                 uint32_t lookbehind, Bytes s, size_t from,
                                 SlopCapture *spans, size_t count) {
    enum { JIT_BADOPTION = -45, JIT_STACKLIMIT = -46, MATCHLIMIT = -47, DEPTHLIMIT = -53,
           HEAPLIMIT = -63, NO_JIT = 0x00002000 };
    bool temporary = false;
    SlopPcreData *data = slop_pcre_scratch(code, groups, &temporary);
    // Search offsets are bytes. Advance a mid-character starting point to
    // the next UTF-8 boundary without manufacturing a new start anchor.
    if (!bytes && from) while (from < s.len && (s.data[from] & 0xc0u) == 0x80u) ++from;
    int rc = bytes || jit ? slop_pcre.match(code, s.data, s.len, from, 0, data, NULL)
                          : slop_pcre_interpret(code, s, from, data);
    bool anchored = lookbehind & SLOP_PCRE_START_ANCHOR;
    lookbehind &= ~(uint32_t)SLOP_PCRE_START_ANCHOR;
    if (rc == JIT_STACKLIMIT || rc == JIT_BADOPTION) {
        rc = slop_pcre.match(code, s.data, s.len, from, NO_JIT, data, NULL);
    } else if (!bytes && jit && !(rc <= -3 && rc >= -23)) {
        // Some PCRE2 versions disagree about empty matches at invalid UTF-8
        // boundaries in JIT and interpreted code. Keep the interpreter's
        // behavior on malformed input. Never bypass PCRE2's UTF checks.
        // Check the reported lookbehind, the search through the match and
        // the following character. A failed search checks the rest of the
        // subject. Rerun on the interpreter if this window is malformed.
        // PCRE2 reports lookbehind in characters. Reserve four bytes each
        // and allow for a partial character at the left edge.
        size_t end = rc > 0 ? slop_pcre.get_ovector_pointer(data)[1] : s.len;
        size_t back = lookbehind < UINT32_MAX / 4 ? 4 * ((size_t)lookbehind + 1) : SIZE_MAX;
        size_t lo = from > back ? from - back : 0;
        for (int k = 0; lo && k < 3 && lo < from && (s.data[lo] & 0xc0u) == 0x80u; ++k) ++lo;
        if (end > s.len || end < from) end = s.len;
        if (!slop_pcre_utf8(s, lo, end == s.len ? s.len : end + 1))
            rc = slop_pcre.match(code, s.data, s.len, from, NO_JIT, data, NULL);
    }
    if (rc == -1 && !bytes && !anchored && from < s.len && s.data[s.len-1] >= 0x80) {
        // The interpreter never tries the empty string after malformed bytes
        // at the very end. A search from there can only find an empty match.
        size_t lo = s.len - 1;
        while (lo && s.len - lo < 4 && (s.data[lo] & 0xc0u) == 0x80u) --lo;
        if (sl_utf8_error((Bytes){s.data + lo, s.len - lo}) != s.len - lo)
            rc = slop_pcre.match(code, s.data, s.len, s.len, NO_JIT, data, NULL);
    }
    // \G stands for the offset where the search began, so do not move that.
    if ((rc == MATCHLIMIT || rc == DEPTHLIMIT || rc == HEAPLIMIT) && !anchored)
        rc = slop_pcre_retry(code, bytes, jit, s, from, data);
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
