#ifndef SLOP_WIN32_SEARCH_H
#define SLOP_WIN32_SEARCH_H

// Do not change the meaning of an ERE by accepting it in a different
// engine. Fallible callers can inspect the diagnostic before compiling.
typedef struct SlopPattern *Pattern;

static inline bool sl_pcre_available(void) { return false; }

static inline Bytes sl_regex_error(Bytes source, bool fold) {
    (void)source; (void)fold;
    static const uint8_t text[] = "POSIX regular expressions unavailable on Windows";
    return (Bytes){text, sizeof text - 1};
}

static inline Bytes sl_pcre_error(Bytes source, bool fold) {
    (void)source; (void)fold;
    static const uint8_t text[] = "PCRE2 unavailable";
    return (Bytes){text, sizeof text - 1};
}

static inline Bytes sl_pcre_bytes_error(Bytes source, bool fold) {
    return sl_pcre_error(source, fold);
}

static inline Pattern sl_regex_compile(Bytes source, bool fold) {
    slop_fail_bytes(sl_regex_error(source, fold));
}

static inline Pattern sl_pcre_compile(Bytes source, bool fold) {
    slop_fail_bytes(sl_pcre_error(source, fold));
}

static inline Pattern sl_pcre_bytes_compile(Bytes source, bool fold) {
    return sl_pcre_compile(source, fold);
}

static inline SlopCapture slop_capture(Pattern p, Bytes s, size_t from, size_t group) {
    (void)p; (void)s; (void)from; (void)group;
    slop_fail_check("regular expression search unavailable on Windows");
}

// Literal and single-star patterns already use bounded byte comparisons
// in sl_glob_test. The remaining patterns need fnmatch.
static inline bool slop_fnmatch(Bytes pattern, Bytes text, bool fold) {
    (void)pattern; (void)text; (void)fold;
    slop_fail_check("extended glob patterns unavailable on Windows");
}

#endif
