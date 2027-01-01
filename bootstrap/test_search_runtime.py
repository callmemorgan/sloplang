"""Bounded byte search, POSIX regex subjects, PCRE2 UTF checks and failure text."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import random
import re
import resource
import shlex
import shutil
import signal
import struct
import subprocess
import tempfile
import sys
import unittest
from unittest.mock import patch

from bootstrap.program_test import STRICT, build_c
from bootstrap.sources import HERE


ZIG = shutil.which(os.environ.get("ZIG", "zig"))


# One harness serves every configuration. Subjects live in exact-size heap
# blocks with no terminator, so a sanitizer sees any read past the slice.
HARNESS = rb"""
#ifdef SEARCH_GNU
#define _GNU_SOURCE
#endif
#include <errno.h>
#include <regex.h>
#if defined(__linux__) && defined(SEARCH_GNU)
#include <sys/mman.h>
#include <unistd.h>
#endif
#ifdef SEARCH_NO_STARTEND
#undef REG_STARTEND
#endif
#include "runtime.h"
// Count work performed by Slop helpers, independent of host load or clock.
// The C library and regex engine themselves are outside these counters.
static size_t allocated, compared, validated;
static inline void *counted_alloc(size_t n) {
    allocated += n;
    return malloc(n);
}
static inline int counted_compare(const void *a, const void *b, size_t n) {
    compared += n;
    return memcmp(a, b, n);
}
static inline size_t counted_utf8(Bytes s) {
    validated += s.len;
    return sl_utf8_error(s);
}
// Answer like glibc when malloc fails, for this many calls. A negative number
// leaves the error of a failed malloc behind after a normal search.
static int starved;
static inline int starved_regexec(const regex_t *re, const char *text, size_t n, regmatch_t *m,
                                  int flags) {
    int rc = REG_NOMATCH;
    if (starved > 0) m[0].rm_so = m[0].rm_eo = -1;
    else rc = regexec(re, text, n, m, flags);
    if (!starved) return rc;
    starved += starved < 0 ? 1 : -1;
    errno = ENOMEM;
    return rc;
}
// Count the manual long-needle loop too. Its first byte was found by memchr.
#define SLOP_SEARCH_TRACE(n) (compared += (n))
#define regexec starved_regexec
#define malloc counted_alloc
#define memcmp counted_compare
#define sl_utf8_error counted_utf8
#include "byte_search.h"
#undef sl_utf8_error
#undef memcmp
#undef malloc
#undef regexec
#undef SLOP_SEARCH_TRACE

static uint8_t *take(FILE *in, size_t n) {
    uint8_t *p = malloc(n ? n : 1);
    if (!p || (n && fread(p, 1, n, in) != n)) abort();
    return p;
}

static uint32_t word(FILE *in, bool *done) {
    uint8_t b[4];
    size_t got = fread(b, 1, 4, in);
    if (!got) { *done = true; return 0; }
    if (got != 4) abort();
    return (uint32_t)b[0] | (uint32_t)b[1] << 8 | (uint32_t)b[2] << 16 | (uint32_t)b[3] << 24;
}

static void endpoint(size_t n) {
    if (n == SIZE_MAX) printf(" -");
    else printf(" %zu", n);
}

// Walk the matches the way the grep and awk apps do: one call per accessor.
static void find_all(Pattern p, Bytes s, size_t from) {
    for (int i = 0; i < 64 && from <= s.len; ++i) {
        if (!sl_regex_found(p, s, from)) break;
        size_t a = sl_regex_start(p, s, from), b = sl_regex_end(p, s, from);
        printf(" %zu:%zu", a, b);
        endpoint(sl_regex_capture_start(p, s, from, 1));
        endpoint(sl_regex_capture_end(p, s, from, 1));
        if (b == s.len) break;
        from = b > a ? b : b + 1;
    }
}

#ifdef REG_STARTEND
// The previous implementation: the whole slice, terminated, from offset 0.
static void reference(Bytes pattern, bool fold, Bytes s, size_t from) {
    char *expr = malloc(pattern.len + 1);
    if (!expr) abort();
    memcpy(expr, pattern.data, pattern.len);
    expr[pattern.len] = 0;
    regex_t re;
    int options = REG_EXTENDED | (fold ? REG_ICASE : 0);
#ifdef __APPLE__
    options |= REG_ENHANCED;
#endif
    if (regcomp(&re, expr, options)) abort();
    char *text = malloc(s.len + 1);
    memcpy(text, s.data, s.len);
    text[s.len] = 0;
    for (int i = 0; i < 64 && from <= s.len; ++i) {
        regmatch_t m[2];
        m[0].rm_so = (regoff_t)from;
        m[0].rm_eo = (regoff_t)s.len;
        int rc = regexec(&re, text, re.re_nsub ? 2 : 1, m,
                         REG_STARTEND | (from ? REG_NOTBOL : 0));
        if (rc == REG_NOMATCH) break;
        if (rc) abort();
        size_t a = (size_t)m[0].rm_so, b = (size_t)m[0].rm_eo;
        printf(" %zu:%zu", a, b);
        if (re.re_nsub && m[1].rm_so >= 0) printf(" %zu %zu", (size_t)m[1].rm_so,
                                                  (size_t)m[1].rm_eo);
        else printf(" - -");
        if (b == s.len) break;
        from = b > a ? b : b + 1;
    }
    regfree(&re);
    free(text);
    free(expr);
}
#endif

#ifdef SLOP_PCRE_NATIVE
// PCRE2 checks the UTF-8 it is given on every call, so count those bytes.
static size_t offered;
static int (*pcre_match)(const SlopPcreCode *, const uint8_t *, size_t, size_t, uint32_t,
                         SlopPcreData *, struct pcre2_real_match_context_8 *);
static int counted_match(const SlopPcreCode *code, const uint8_t *text, size_t n, size_t from,
                         uint32_t options, SlopPcreData *data,
                         struct pcre2_real_match_context_8 *context) {
    offered += n - from;
    return pcre_match(code, text, n, from, options, data, context);
}

// Say that PCRE2 ran out of steps, unless it matches where it began.
static int starved_match(const SlopPcreCode *code, const uint8_t *text, size_t n, size_t from,
                         uint32_t options, SlopPcreData *data,
                         struct pcre2_real_match_context_8 *context) {
    int rc = pcre_match(code, text, n, from, options, data, context);
    return rc == -1 || (rc > 0 && slop_pcre.get_ovector_pointer(data)[0] > from) ? -47 : rc;
}

// Search the whole subject on the interpreter with one direct call each.
static void whole(Pattern p, Bytes s, size_t from) {
    SlopPcreData *data = slop_pcre.match_data_create_from_pattern(p->pcre, NULL);
    if (!data) abort();
    for (int i = 0; i < 64 && from <= s.len; ++i) {
        while (from && from < s.len && (s.data[from] & 0xc0) == 0x80) ++from;
        int rc = slop_pcre.match(p->pcre, s.data, s.len, from, 0x2000, data, NULL);
        if (rc == -1 || (rc <= -3 && rc >= -23)) break;
        if (rc <= 0) abort();
        size_t *at = slop_pcre.get_ovector_pointer(data);
        printf(" %zu:%zu", at[0], at[1]);
        endpoint(rc > 1 ? at[2] : SIZE_MAX);
        endpoint(rc > 1 ? at[3] : SIZE_MAX);
        if (at[1] == s.len) break;
        from = at[1] > at[0] ? at[1] : at[1] + 1;
    }
    slop_pcre.match_data_free(data);
}
#endif

static int work(const char *what, size_t n) {
    uint8_t *buf = malloc(n);
    if (!buf) abort();
    Bytes s = {buf, n};
    size_t count = 0;
    allocated = compared = validated = 0;
    if (!strcmp(what, "pcre")) {
        // Two-byte characters with a match every 1000 bytes.
        if (!sl_pcre_available()) { puts("nopcre"); return 0; }
        for (size_t i = 0; i + 1 < n; i += 2) memcpy(buf + i, "\xc3\xa9", 2);
        for (size_t i = 0; i + 1 < n; i += 1000) memcpy(buf + i, "Zq", 2);
        Pattern p = sl_pcre_compile((Bytes){(const uint8_t *)"Zq", 2}, false);
        for (size_t from = 0; from < n; ++count) {
            if (sl_regex_start(p, s, from) == n) break;
            from = sl_regex_end(p, s, from);
        }
#ifdef SLOP_PCRE_NATIVE
    } else if (!strcmp(what, "pcre-ahead") || !strcmp(what, "pcre-miss")) {
        if (!sl_pcre_available()) { puts("nopcre"); return 0; }
        for (size_t i = 0; i < n; ++i) buf[i] = i % 8 || what[5] == 'm' ? 'b' : 'a';
        Pattern p = sl_pcre_compile((Bytes){(const uint8_t *)"a(?=b)", 6}, false);
        pcre_match = slop_pcre.match;
        slop_pcre.match = counted_match;
        for (size_t from = 0; sl_regex_found(p, s, from); ++count) from = sl_regex_end(p, s, from);
        validated = offered;
#endif
    } else if (!strcmp(what, "ere-tail")) {
        memset(buf, 'a', n);
        Pattern p = sl_regex_compile((Bytes){(const uint8_t *)"a$", 2}, false);
        allocated = 0;
        for (size_t i = 0; i < 500; ++i) count += sl_regex_start(p, s, n - 8) == n - 1;
    } else if (!strcmp(what, "ere-all")) {
        memset(buf, 'a', n);
        Pattern p = sl_regex_compile((Bytes){(const uint8_t *)"x", 1}, false);
        for (size_t i = 0; i < n; i += 1024) buf[i] = 'x';
        allocated = 0;
        for (size_t i = 0; i < n; i += 1024) count += sl_regex_start(p, s, i) == i;
    } else if (!strcmp(what, "find")) {
        // A periodic needle over a periodic haystack, without memmem.
        memset(buf, 'a', n);
        uint8_t needle[4096];
        memset(needle, 'a', sizeof needle);
        needle[sizeof needle - 1] = 'b';
        count = sl_find_bytes(s, 0, (Bytes){needle, sizeof needle});
    } else abort();
    printf("%zu %zu %zu %zu\n", count, allocated, compared, validated);
    free(buf);
    return 0;
}

int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "features")) {
#ifdef REG_STARTEND
        puts("bounded");
#ifndef SLOP_REGEXEC_COPY
        puts("direct");
#endif
#endif
        return 0;
    }
#if defined(__linux__) && defined(SEARCH_GNU)
    if (argc == 2 && !strcmp(argv[1], "guard")) {
        size_t n = (size_t)sysconf(_SC_PAGESIZE);
        uint8_t *buf = mmap(NULL, 2*n, PROT_READ|PROT_WRITE, MAP_PRIVATE|MAP_ANONYMOUS, -1, 0);
        if (buf == MAP_FAILED || mprotect(buf + n, n, PROT_NONE)) abort();
        memset(buf, 'a', n);
        Pattern re = sl_regex_compile((Bytes){(const uint8_t *)"a$", 2}, false);
        Bytes s = {buf, n};
        if (sl_regex_start(re, s, 0) != n-1 || sl_regex_end(re, s, n-1) != n) abort();
        if (munmap(buf, 2*n)) abort();
        return 0;
    }
#endif
    if (argc == 5 && !strcmp(argv[1], "starved")) {
        Pattern re = sl_regex_compile((Bytes){(const uint8_t *)argv[3], strlen(argv[3])}, false);
        starved = atoi(argv[2]);
        errno = ENOMEM;  // Left over from something else.
        Bytes s = {(const uint8_t *)argv[4], strlen(argv[4])};
        puts(sl_regex_capture_start(re, s, 0, 1) == SIZE_MAX ? "none" : "match");
        return 0;
    }
    // glibc keeps every matcher state it builds, and random text leads to a
    // large new one at nearly every byte. One byte gives the right answer.
    if (argc == 2 && !strcmp(argv[1], "states")) {
        Pattern re = sl_regex_compile((Bytes){(const uint8_t *)"^[ab]*a[ab]{200}$", 17}, false);
        uint8_t text[400];
        uint32_t bits = 1;
        for (int i = 0; i < 100; ++i) {
            for (size_t j = 0; j < sizeof text; ++j) {
                bits = bits * 1103515245 + 12345;
                text[j] = bits >> 16 & 1 ? 'a' : 'b';
            }
            bool found = sl_regex_found(re, (Bytes){text, sizeof text}, 0);
            if (found != (text[sizeof text - 201] == 'a')) { puts("wrong"); return 0; }
        }
        puts("right");
        return 0;
    }
    if (argc > 1 && !strcmp(argv[1], "fail")) {
        size_t n = (size_t)strtoul(argv[2], NULL, 10);
        uint8_t *message = take(stdin, n);
        slop_workers_active = argc > 3;
        slop_require_bytes(true, (Bytes){message, n});
        slop_require_bytes(false, (Bytes){message, n});
        return 0;
    }
    if (argc == 4 && !strcmp(argv[1], "work")) return work(argv[2], strtoul(argv[3], NULL, 10));
    for (;;) {
        bool done = false;
        uint32_t head = word(stdin, &done);
        if (done) break;
        char kind = (char)(head & 0xff);
        bool fold = (head >> 8) & 1;
        size_t plen = word(stdin, &done);
        Bytes pattern = {take(stdin, plen), plen};
        size_t slen = word(stdin, &done);
        Bytes s = {take(stdin, slen), slen};
        size_t from = word(stdin, &done);
        printf("%c", kind);
        if (kind == 'E') find_all(sl_regex_compile(pattern, fold), s, from);
#ifdef REG_STARTEND
        else if (kind == 'R') reference(pattern, fold, s, from);
#endif
        else if (kind == 'P' || kind == 'B') {
            if (!sl_pcre_available()) printf(" nopcre");
            else find_all(kind == 'P' ? sl_pcre_compile(pattern, fold)
                                      : sl_pcre_bytes_compile(pattern, fold), s, from);
        }
#ifdef SLOP_PCRE_NATIVE
        else if (kind == 'W' && sl_pcre_available()) whole(sl_pcre_compile(pattern, fold), s, from);
        else if ((kind == 'S' || kind == 's') && sl_pcre_available()) {
            Pattern p = kind == 'S' ? sl_pcre_compile(pattern, fold) : sl_pcre_bytes_compile(pattern, fold);
            pcre_match = slop_pcre.match;
            slop_pcre.match = starved_match;
            find_all(p, s, from);
            slop_pcre.match = pcre_match;
        }
        else if (kind == 'J' && sl_pcre_available()) printf(" %d", sl_pcre_compile(pattern, fold)->jit);
#endif
        else if (strchr("JWSs", kind)) printf(" nopcre");
        else if (kind == 'F') printf(" %zu", sl_find_bytes(s, from, pattern));
        else if (kind == 'f') printf(" %zu", sl_find_ascii_fold(s, from, pattern));
        else abort();
        printf("\n");
        free((void *)pattern.data);
        free((void *)s.data);
    }
    return 0;
}
"""


# Compare every byte search with its definition, one byte at a time. Each slice
# touches a page that stops the program if anything reads it.
LANES = rb"""
#define _GNU_SOURCE
#include <sys/mman.h>
#include <unistd.h>
#include "runtime.h"
#include "system.h"

// Each of these is the definition of a search, one byte at a time.
static uint8_t lower(uint8_t x) { return x >= 'A' && x <= 'Z' ? (uint8_t)(x + 32) : x; }
static bool within(uint8_t x, Bytes set) {
    for (size_t i = 0; i < set.len; ++i) if (set.data[i] == x) return true;
    return false;
}
static size_t plain_bytes(Bytes s, size_t from, Bytes x, bool fold) {
    for (; x.len <= s.len - from; ++from) {
        size_t i = 0;
        while (i < x.len && (fold ? lower(s.data[from+i]) == lower(x.data[i]) : s.data[from+i] == x.data[i])) ++i;
        if (i == x.len) return from;
    }
    return s.len;
}
static size_t plain_set(Bytes s, size_t from, Bytes set, bool skip) {
    while (from < s.len && within(s.data[from], set) == skip) ++from;
    return from;
}
static size_t plain_range(Bytes s, size_t from, uint8_t low, uint8_t high) {
    while (from < s.len && s.data[from] >= low && s.data[from] <= high) ++from;
    return from;
}
static size_t plain_control(Bytes s, size_t from, uint8_t a, uint8_t b) {
    while (from < s.len && s.data[from] >= 32 && s.data[from] != a && s.data[from] != b) ++from;
    return from;
}
static size_t plain_ascii(Bytes s, size_t from) {
    while (from < s.len && s.data[from] < 128) ++from;
    return from;
}
static size_t plain_count(Bytes s, uint8_t c) {
    size_t n = 0;
    for (size_t i = 0; i < s.len; ++i) n += s.data[i] == c;
    return n;
}
static uint64_t plain_marks(Bytes s, size_t from, Bytes set) {
    uint64_t out = 0;
    for (size_t k = 0; k < 64 && from + k < s.len; ++k)
        if (within(s.data[from+k], set)) out |= UINT64_C(1) << k;
    return out;
}

static void same(const char *name, Bytes s, size_t from, Bytes x, uint64_t got, uint64_t want) {
    if (got == want) return;
    printf("%s in %zu bytes from %zu with %zu: %llx, not %llx\n", name, s.len, from, x.len,
           (unsigned long long)got, (unsigned long long)want);
    exit(1);
}

static void sets(Bytes s, size_t from, Bytes set) {
    same("find_any", s, from, set, sl_find_any(s, from, set), plain_set(s, from, set, false));
    same("skip_any", s, from, set, sl_skip_any(s, from, set), plain_set(s, from, set, true));
    same("mark_any", s, from, set, sl_mark_any(s, from, set), plain_marks(s, from, set));
}
static void single(Bytes s, size_t from, uint8_t a, uint8_t b) {
    Bytes one = {&a, 1}, rest = {s.data + from, s.len - from};
    uint8_t low = a < b ? a : b, high = a < b ? b : a;
    same("find_byte", s, from, one, sl_find_byte(s, from, a), plain_set(s, from, one, false));
    same("mark_byte", s, from, one, sl_mark_byte(s, from, a), plain_marks(s, from, one));
    same("count_byte", s, from, one, sl_count_byte(rest, a), plain_count(rest, a));
    same("skip_range", s, from, one, sl_skip_range(s, from, low, high), plain_range(s, from, low, high));
    same("skip_range backward", s, from, one, sl_skip_range(s, from, 9, 8), from);
    same("find_control", s, from, one, sl_find_control(s, from, a, b), plain_control(s, from, a, b));
    same("find_non_ascii", s, from, one, sl_find_non_ascii(s, from), plain_ascii(s, from));
}
// Only one byte isn't ASCII. The check covers s[lo..hi) and may look at three more.
static void windows(Bytes s, size_t at) {
#ifdef SLOP_PCRE_NATIVE
    for (size_t hi = at > 2 ? at - 2 : 0; hi <= at + 4 && hi <= s.len; ++hi)
        for (size_t lo = 0; lo <= hi; lo += lo < 2 ? 1 : 29)
            same("slop_pcre_utf8", s, lo, (Bytes){NULL, hi}, slop_pcre_utf8(s, lo, hi), at < lo || at >= hi);
#else
    (void)s, (void)at;
#endif
}
static void needles(Bytes s, size_t from, Bytes x) {
    same("find_bytes", s, from, x, sl_find_bytes(s, from, x), plain_bytes(s, from, x, false));
    same("find_ascii_fold", s, from, x, sl_find_ascii_fold(s, from, x), plain_bytes(s, from, x, true));
}

static uint32_t seed = 1;
static uint32_t pick(uint32_t n) {
    seed = seed * 1664525u + 1013904223u;
    return (seed >> 8) % n;
}
// Few different values, so that searches nearly match. Edges of each comparison come up often.
static uint8_t letter(unsigned kind) {
    static const uint8_t edges[] = {0, 31, 32, 34, 64, 91, 92, 96, 123, 127, 128, 159, 255};
    return kind == 0 ? "abAB"[pick(4)] : kind == 1 ? edges[pick(sizeof edges)] : kind == 2 ? 'a' : (uint8_t)pick(256);
}

enum { ROOM = 1024 };
static uint8_t *edge;  // The first byte that nothing may read.
static uint8_t *before;  // One past a page that nothing may read.

// Every start in a register, and every length around one to four groups of the smallest ones.
static void lengths(unsigned kind, size_t first, size_t last) {
    uint8_t x[40];
    for (size_t n = first; n < last; ++n) {
        uint8_t *text = edge - n;
        for (size_t i = 0; i < n; ++i) text[i] = letter(kind);
        // End a uniform text with a different byte now and then. The answer is then the last place.
        if (kind == 2 && n && pick(2)) text[n-1] = 'b';
        Bytes s = {text, n};
        for (size_t step = 0; step < 6; ++step) {
            size_t from = step == 0 ? 0 : step == 1 ? n : pick((uint32_t)n + 1);
            for (size_t size = 0; size <= 6; ++size) {
                for (size_t i = 0; i < size; ++i) x[i] = n && pick(2) ? text[pick((uint32_t)n)] : letter(kind);
                sets(s, from, (Bytes){x, size});
            }
            single(s, from, n && pick(2) ? text[pick((uint32_t)n)] : letter(kind), letter(kind));
            static const size_t longs[] = {0, 1, 2, 3, 4, 8, 15, 16, 17, 31, 32, 33, 40};
            for (size_t i = 0; i < sizeof longs / sizeof *longs; ++i) {
                size_t size = longs[i], at = n > size ? pick((uint32_t)(n - size) + 1) : 0;
                if (pick(4) == 0 && n >= size) at = n - size;
                for (size_t j = 0; j < size; ++j) x[j] = at + j < n ? text[at+j] : letter(kind);
                if (size && pick(3) == 0) x[pick((uint32_t)size)] ^= pick(2) ? 32 : 1;
                needles(s, from, (Bytes){x, size});
            }
        }
    }
}

// No match in most of them, so that each search goes all the way to the edge. Then one in each place.
static void bounds(void) {
    uint8_t quiet[40];
    for (size_t i = 0; i < sizeof quiet; ++i) quiet[i] = 'q';
    for (size_t at = 0; at < 64; ++at)
        for (size_t n = at; n <= at + 576; n += n < at + 70 ? 1 : 61) {
            // One slice ends at the page behind it. The other begins right after the page in front.
            uint8_t *places[] = {edge - n, before};
            for (unsigned k = 0; k < 2; ++k) {
                memset(places[k], 'z', n);
                Bytes s = {places[k], n};
                size_t from = at;
                for (size_t size = 1; size <= 6; ++size) sets(s, from, (Bytes){quiet, size});
                single(s, from, 'q', 'r');
                single(s, from, 'q', 'z');
                single(s, from, 'z', 'z');
                windows(s, n);
                for (size_t size = 1; size <= 40; size += size < 4 ? 1 : 6) needles(s, from, (Bytes){quiet, size});
                if (from == n) continue;
                size_t hit = from + pick((uint32_t)(n - from));
                places[k][hit] = 200;
                windows(s, hit);
                uint8_t set[] = {200, 'q', 'r', 's', 't', 'u'};
                for (size_t size = 1; size <= 6; ++size) sets(s, from, (Bytes){set, size});
                single(s, from, 200, 'q');
                places[k][hit] = 'q';
                needles(s, from, (Bytes){quiet, 1});
                // Both ends of a needle agree almost everywhere, and only its middle does not.
                uint8_t near[] = "zzzqzzz";
                for (size_t size = 2; size <= 7; ++size) needles(s, from, (Bytes){near, size});
            }
        }
}

// Every byte against every other.
static void pairs(void) {
    for (unsigned a = 0; a < 256; ++a) {
        uint8_t *text = edge - 70;
        memset(text, (int)a, 70);
        for (unsigned b = 0; b < 256; ++b) {
            size_t at = (a * 7 + b) % 70;
            text[at] = (uint8_t)b;
            Bytes s = {text, 70};
            single(s, 0, (uint8_t)b, (uint8_t)(b + 1));
            single(s, 0, (uint8_t)a, (uint8_t)b);
            uint8_t x[] = {(uint8_t)a, (uint8_t)b};
            needles(s, 0, (Bytes){x, 2});
            text[at] = (uint8_t)a;
        }
    }
}

int main(int argc, char **argv) {
    size_t page = (size_t)sysconf(_SC_PAGESIZE), room = (ROOM + page - 1) / page * page;
    uint8_t *map = mmap(NULL, room + 2 * page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (map == MAP_FAILED) abort();
    before = map + page;
    edge = before + room;
    if (mprotect(map, page, PROT_NONE) || mprotect(edge, page, PROT_NONE)) abort();
    const char *part = argc > 1 ? argv[1] : "";
#ifdef SLOP_RVV
    bool vectors = slop_has_rvv();
#else
    bool vectors = false;
#endif
    if (!strcmp(part, "touch")) return *(volatile uint8_t *)(argc > 2 ? before - 1 : edge);
    if (!strcmp(part, "bounds")) bounds();
    else if (!strcmp(part, "pairs")) pairs();
    else lengths((unsigned)atoi(part), 0, 560);
    puts(vectors ? "same with vectors" : "same");
    return 0;
}
"""


def record(kind, pattern, subject, start=0, fold=False):
    return (struct.pack("<II", ord(kind) | fold << 8, len(pattern)) + pattern +
            struct.pack("<I", len(subject)) + subject + struct.pack("<I", start))


def subjects(rng, pieces, count, longest):
    for _ in range(count):
        size = rng.choice((rng.randrange(0, 40), rng.randrange(500, 530),
                           rng.randrange(0, longest)))
        out = bytearray()
        while len(out) < size:
            out += rng.choice(pieces)
        yield bytes(out)


class SearchRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        cls.builds = {}

    def build(self, name, *flags):
        if name not in self.builds:
            exe = self.work / name
            build_c(exe, HARNESS, *STRICT, *flags, timeout=120)
            self.builds[name] = exe
        return self.builds[name]

    def sanitized(self):
        try:
            return self.build("asan", "-DSEARCH_GNU", "-O1", "-g", "-fno-omit-frame-pointer",
                              "-fsanitize=address,undefined", "-fno-sanitize-recover=all", *(() if sys.platform == "darwin" else ("-no-pie",)))
        except subprocess.CalledProcessError:
            self.skipTest("no address sanitizer for this C compiler")

    def run_records(self, exe, data, timeout=120):
        env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
        result = subprocess.run([exe], input=data, capture_output=True, timeout=timeout, env=env)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        return result.stdout.splitlines()

    def ere_records(self, rng):
        patterns = [b"a", b"b+", b"(a|ab)(c|bcd)?", b"^a", b"a$", b"$", b"^", b"x*",
                    rb"\<b", rb"b\>", rb"\bab", rb"\Bb", b"(b*)", b"[^a]", b"a.b", b"(a)\\1"]
        pieces = [b"a", b"b", b"ab", b" ", b"x", b"\0", b"\xff", b"bcd", b"\n"]
        out = []
        for subject in subjects(rng, pieces, 300, 1400):
            pattern = rng.choice(patterns)
            start = rng.choice((0, 1, len(subject), rng.randrange(0, len(subject) + 1)))
            fold = rng.random() < 0.3
            out.append((pattern, subject, start, fold))
        # Word assertions at `from` must see the byte before it.
        for size in (5, 600):
            for pattern in (rb"\<b", rb"\bb", rb"\Bb", rb"b\>"):
                for prefix in (b"a", b" "):
                    subject = b"x" * (size - 2) + prefix + b"b"
                    out.append((pattern, subject, size - 1, False))
        # A partial copy may end in a short alternative or a false word
        # boundary. An earlier start may still beat a complete later match.
        for edge in (128, 256, 512, 1024):
            for start in (0, 3):
                subject = b" " * (edge - 2) + b"aabb" + b" " * 1100
                for pattern in (rb"(a|aabb)", rb"aabb|a", rb"aabb|ab", rb"aa\b",
                                rb"aa$", rb"aa.*z|a", rb"(a)\1b", rb"a{2}b"):
                    out.append((pattern, subject + b"z", start, False))
        return out

    def test_bounded_regex_matches_whole_subject_search(self):
        # Compare each find-all walk with the old whole-subject search.
        plain = self.build("plain", "-DSEARCH_GNU")
        if b"bounded" not in subprocess.check_output([plain, "features"]):
            self.skipTest("the reference walk needs REG_STARTEND")
        rng = random.Random(1)
        cases = self.ere_records(rng)
        data = b"".join(record("E", *c) + record("R", *c) for c in cases)
        for name, exe in (("plain", plain),
                          ("copy", self.build("copy", "-DSEARCH_GNU", "-DSLOP_REGEXEC_COPY")),
                          ("asan", self.sanitized())):
            lines = self.run_records(exe, data)
            self.assertEqual(len(lines), 2 * len(cases))
            for case, got, want in zip(cases, lines[::2], lines[1::2]):
                with self.subTest(build=name, case=case[0] + b" @" + str(case[2]).encode()):
                    self.assertEqual(got[1:], want[1:])

    @unittest.skipUnless(os.path.exists("/proc/self/maps"), "Linux guard-page check")
    def test_unterminated_slice_next_to_an_unreadable_page(self):
        for exe in (self.build("plain", "-DSEARCH_GNU"), self.sanitized()):
            run = subprocess.run([exe, "guard"], input=b"", capture_output=True, timeout=10)
            self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b"", b""))

    def test_regex_without_startend(self):
        # musl and WASI lack REG_STARTEND. A NUL from `from` on is fatal;
        # one before it is not passed to regexec, so it is harmless.
        exe = self.build("no-startend", "-DSEARCH_NO_STARTEND")
        lines = self.run_records(exe, record("E", b"(b)", b"\0" * 600 + b"ab", 600) +
                                 record("E", b"(b)", b"a\0b", 2) +
                                 record("E", b"^b", b"xxb", 2) +
                                 # Documented: \< at `from` cannot see the byte before.
                                 record("E", rb"\<b", b"a" * 600 + b"b", 600))
        self.assertEqual(lines, [b"E 601:602 601 602", b"E 2:3 2 3", b"E", b"E 600:601 - -"])
        for subject, start in ((b"ab\0", 0), (b"a" * 600 + b"\0b", 100)):
            result = subprocess.run([exe], input=record("E", b"b", subject, start),
                                    capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 2)
            self.assertIn(b"binary regex subjects require REG_STARTEND", result.stderr)

    def test_regex_that_runs_out_of_memory_is_not_a_miss(self):
        exe = self.build("plain", "-DSEARCH_GNU")
        stop = (2, b"", b"bootstrap failure: regex match failed\n")
        found, none = (0, b"match\n", b""), (0, b"none\n", b"")
        # malloc can also leave ENOMEM behind and succeed. Then the first no was
        # right, and the second one has no error. A back-reference gets no second
        # try, since even a match can be wrong. If it repeats, a long text is
        # searched in another thread, which has its own errno.
        repeated, long = r"a(b|a)(\1)*c", "x" * 9000
        for calls, pattern, text, expected in (
                (0, "(b)", "ab", found), (0, "(b)", "aa", none), (1, "(b)", "ab", stop),
                (1, "(b)", "aa", none), (2, "(b)", "aa", stop),
                (0, r"(b)\1", "ab", none), (1, r"(b)\1", "ab", stop),
                (-1, "(b)", "ab", found), (-1, "(b)", "aa", none), (-1, r"(b)\1", "abb", stop),
                (0, repeated, long + "aaac", found), (0, repeated, long, none),
                (1, repeated, long + "aaac", stop), (-1, repeated, long, stop)):
            with self.subTest(calls=calls, pattern=pattern, text=text[-9:]):
                run = subprocess.run([exe, "starved", str(calls), pattern, text],
                                     capture_output=True, timeout=10)
                self.assertEqual((run.returncode, run.stdout, run.stderr), expected)

    @unittest.skipUnless(os.path.exists("/proc/self/maps"), "Linux address-space limit")
    def test_regex_under_a_memory_limit(self):
        exe = self.build("plain", "-DSEARCH_GNU")
        ran_out = False
        for limit in (64, 128):
            with self.subTest(megabytes=limit):
                run = subprocess.run([exe, "states"], capture_output=True, timeout=60,
                                     preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_AS,
                                                                           (limit << 20,) * 2))
                if run.stdout == b"right\n":
                    continue
                ran_out = True
                self.assertEqual((run.returncode, run.stdout, run.stderr),
                                 (2, b"", b"bootstrap failure: regex match failed\n"))
        if not ran_out:
            self.skipTest("this regex engine needs little memory")

    def test_regex_takes_a_bounded_slice_or_copies_only_the_required_suffix(self):
        size = 512 * 1024
        exe = self.build("plain", "-DSEARCH_GNU")
        if b"bounded" in subprocess.check_output([exe, "features"]):
            for binary in (exe, self.build("copy", "-DSEARCH_GNU", "-DSLOP_REGEXEC_COPY"),
                           self.sanitized()):
                values = subprocess.check_output([binary, "work", "ere-all", str(size)], timeout=20)
                count, allocated, _, _ = map(int, values.split())
                self.assertEqual(count, size // 1024)
                self.assertLessEqual(allocated, size)
        for options in ((), ("-DSLOP_REGEXEC_COPY",), ("-DSEARCH_NO_STARTEND",)):
            binary = self.build("tail" + "".join(options), "-DSEARCH_GNU", *options)
            values = subprocess.check_output([binary, "work", "ere-tail", str(size)], timeout=20)
            count, allocated, _, _ = map(int, values.split())
            self.assertEqual(count, 500)
            self.assertLessEqual(allocated, 500 * 10)

    def test_exact_search_without_memmem(self):
        # Without _GNU_SOURCE there is no memmem. Repetitive long needles
        # hand off to two-way search; everything must agree with bytes.find.
        rng = random.Random(2)
        cases = []
        pieces = [b"a", b"a", b"a", b"b", b"ab", b"\0", b"\xff"]
        for subject in subjects(rng, pieces, 400, 9000):
            n = rng.choice((1, 2, 16, 17, 33, 100, 4500))
            if subject and rng.random() < 0.5:
                at = rng.randrange(0, len(subject))
                needle = subject[at:at + n]
            else:
                needle = b"a" * (n - 1) + rng.choice((b"b", b"a", b"\0"))
            if not needle:
                continue
            start = rng.randrange(0, len(subject) + 1) if subject else 0
            cases.append((needle, subject, start))
        cases.append((b"a" * 40 + b"b", b"a" * 20000 + b"b", 0))
        cases.append((b"a" * 40 + b"b", b"a" * 20000 + b"b" + b"a" * 40 + b"b", 0))
        # The budget is exceeded at the last possible starting position.
        cases.append((b"a" * 4095 + b"b", b"a" * 4097, 0))
        data = b"".join(record("F", *c) for c in cases)
        for flags in ((), ("-DSEARCH_GNU",)):
            exe = self.build("find" if not flags else "plain", *flags)
            lines = self.run_records(exe, data)
            self.assertEqual(len(cases), len(lines))
            for (needle, subject, start), got in zip(cases, lines):
                pos = subject.find(needle, start)
                with self.subTest(flags=flags, needle=len(needle), size=len(subject), start=start):
                    self.assertEqual(got, b"F %d" % (len(subject) if pos < 0 else pos))
        size = 1024 * 1024
        out = subprocess.check_output([self.build("find"), "work", "find", str(size)], timeout=20)
        result, _, compared, _ = map(int, out.split())
        self.assertEqual(result, size)
        # At least two 4095-byte mismatches before switching to two-way search.
        self.assertGreaterEqual(compared, 2 * 4095)
        self.assertLessEqual(compared, size * 2)

    def test_folded_long_search_still_agrees(self):
        rng = random.Random(3)
        cases = []
        for subject in subjects(rng, [b"a", b"A", b"b", b"B", b"\xc1"], 200, 5000):
            n = rng.choice((33, 34, 100))
            needle = bytes(rng.choice(b"aAbB") for _ in range(n - 1)) + rng.choice((b"b", b"a"))
            start = rng.randrange(0, len(subject) + 1) if subject else 0
            cases.append((needle, subject, start))
        lines = self.run_records(self.build("plain", "-DSEARCH_GNU"),
                                 b"".join(record("f", *c) for c in cases))
        for (needle, subject, start), got in zip(cases, lines):
            pos = subject.lower().find(needle.lower(), start)
            self.assertEqual(got, b"f %d" % (len(subject) if pos < 0 else pos))

    def test_failure_message_is_written_exactly(self):
        exe = self.build("plain", "-DSEARCH_GNU")
        for message in (b"x" * 400 + b"!", b"before\0after", b"", b"\xff tail"):
            for workers in ((), ("workers",)):
                with self.subTest(size=len(message), workers=bool(workers)):
                    result = subprocess.run([exe, "fail", str(len(message)), *workers],
                                            input=message, capture_output=True, timeout=10)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, b"")
                    self.assertEqual(result.stderr, b"bootstrap failure: " + message + b"\n")

    def pcre_cases(self, rng):
        patterns = [b"^", b"$", rb"\b", rb"\B", b"", b"x*", b"(.+)", b"(\xc3\xa9|x)?",
                    rb"(?<=\xc3\xa9)\w", rb"(?<=ab|c)(x)", rb"\w+", b".", rb"(x)?$",
                    rb"\X", b"(?<=a)", rb"a\Kb", rb"(?!\x{e9})."]
        pieces = [b"a", b"x", b"\xc3\xa9", b"\xe2\x82\xac", b"\xff", b"\x80", b"\xc3", b" ",
                  b"\0", b"ab", b"c"]
        out = []
        for subject in subjects(rng, pieces, 1000, 1500):
            pattern = rng.choice(patterns)
            start = rng.choice((0, 1, len(subject), rng.randrange(0, len(subject) + 1)))
            out.append((pattern, subject, start, rng.random() < 0.2))
        # A valid stretch after invalid bytes, with invalid bytes far ahead.
        for pad in (8, 30, 600):
            subject = b"\xff" + b"a" * pad + b"x" * 3 + b"\xc3\xa9" * pad + b"\x80"
            for pattern in (rb"\b", b"(x)?", b"$", b"(?<=a)x", rb"\B"):
                out.append((pattern, subject, 1 + pad, False))
                out.append((pattern, subject, 3, False))
        # An invalid byte just before `from` is inside the lookbehind window.
        for pad in (4, 600):
            for bad in (b"\xff", b"\x80", b"\xc3"):
                subject = b"x" * pad + bad + b"ab" * pad
                for pattern in (rb"\B", rb"\b", b"(?<=a)", rb"(?<=\w\w)b", b"^"):
                    out.append((pattern, subject, pad + len(bad), False))
        for pattern in (rb"(?=.*?\b)", rb"(?!.*?\B)", rb"a\K(?=.*?\b)", rb"(?(?=.+\b)a|b)"):
            for start in (0, 1, 4):
                out.append((pattern, b"abc\xffdz", start, False))
        # Long valid stretches, where the interpreter can stop early. Some of
        # these patterns must read far ahead, or to the end of the subject.
        patterns = [b"a(?=b)", b"b(?!a)", rb"a\K(?=(b))", b"(?(?=ab)a|\xc3\xa9)", b"(?=.{300}(b))",
                    b"(?s)c(?=.*(a))", b"(?s)a(?!.*c)", b"(?=x)|$", rb"(?=x)|\z", rb"(?=x)|\Z",
                    rb"(?m)(?=x)|$", rb"(?=x)|a\R", rb"(?=x)|\X\b", rb"\Ga(?=b)|c",
                    b"(*CRLF)(?m)(?=x)|b$", b"(*LIMIT_MATCH=100000)a(?=b)", b"(*COMMIT)(?=c)c",
                    b"((?=a)a(?1)?b)", b"(?<=\xc3\xa9)(?=(b))", rb"(?m)b(?=\s)(\s^a)?",
                    rb"(*ANY)(?m)b(?=(\R^b)?)", rb"(?=c)|b$\s"]
        pieces = [b"a", b"b", b"b", b"ab", b"\xc3\xa9", b"\xe2\x82\xac", b"\r\n", b"\r", b" ", b"\n"]
        for subject in subjects(rng, pieces, 900, 9000):
            cut = rng.randrange(0, len(subject) + 1)
            subject = subject[:cut] + rng.choice((b"", b"c", b"\xff", b"\n")) + subject[cut:]
            out.append((rng.choice(patterns), subject, rng.randrange(0, len(subject) + 1), False))
        # The interpreter stops early near offset 256. Multiline ^ must still
        # see a newline just before that point.
        for line in (b"\n", b"\r", b"\r\n", b"\v", b"\xc2\x85", b"\xe2\x80\xa8", b"\xe2\x80\xa9"):
            for pad in range(248, 257):
                subject = b"x" * pad + b"a" + line + b"b" + b"x" * 4000
                for pattern in (rb"(*ANY)(?m)a(?=\R)(\R^b)?", rb"(*ANY)(?m)a(?!\R^b)|b"):
                    out.append((pattern, subject, 0, False))
        out.append((rb"(*NUL)(?m)a(?=\0)(\0^b)?", b"x" * 254 + b"a\0b" + b"x" * 4000, 0, False))
        return out

    def test_utf_forward_probes_do_not_trust_a_short_jit_window(self):
        # Some PCRE2 versions agree even on the malformed subject. Check
        # the engine choice independently of which version is installed.
        probes = [rb"(?=.*?\b)", rb"(?!.*?\B)", rb"a\Kb", rb"(?(?=.+\b)a|b)"]
        data = b"".join(record("J", pattern, b"") for pattern in probes)
        results = self.run_records(self.build("plain", "-DSEARCH_GNU"), data)
        if results[0] == b"J nopcre":
            self.skipTest("no PCRE2-8 library for this C target")
        self.assertEqual(results, [b"J 0"] * len(probes))

    def test_pcre_jit_answers_match_the_interpreter(self):
        # JIT results stand only when the bytes they involve are valid UTF-8.
        # Every find-all walk must match the interpreter-only build exactly.
        rng = random.Random(4)
        cases = self.pcre_cases(rng)
        data = b"".join(record(kind, *c) for kind in "PBW" for c in cases)
        fast = self.run_records(self.build("plain", "-DSEARCH_GNU"), data)
        if fast[0] == b"P nopcre":
            self.skipTest("no PCRE2-8 library for this C target")
        slow = self.run_records(self.build("interpreter", "-DSEARCH_GNU", "-DSLOP_NO_PCRE2_JIT"),
                                data)
        checked = self.run_records(self.sanitized(), data)
        self.assertEqual(len(fast), 3 * len(cases))
        self.assertEqual(len(slow), len(fast))
        self.assertEqual(len(checked), len(fast))
        for i, (got, want, asan) in enumerate(zip(fast, slow, checked)):
            pattern, subject, start, fold = cases[i % len(cases)]
            with self.subTest(pattern=pattern, size=len(subject), start=start, fold=fold):
                self.assertEqual(got, want)
                self.assertEqual(asan, want)
        # The runtime also finds an empty match after malformed bytes at the
        # end of a subject. In every other case one direct call must agree.
        for case, got, want in zip(cases, slow, slow[2 * len(cases):]):
            if not case[1].decode(errors="replace").endswith("\ufffd"):
                with self.subTest(pattern=case[0], size=len(case[1]), start=case[2]):
                    self.assertEqual(got[1:], want[1:])

    def test_pcre_answers_do_not_change_after_running_out_of_steps(self):
        # Every search that does not match at its first offset must take the
        # other route to the same answer, groups included.
        rng = random.Random(5)
        patterns = [rb"\bab", b"(a|ab)(c|bcd)?", b"(?<=a)(b+?)", b"(?m)^(b*)$", rb"(?:a+)+b|(\s)x",
                    b"(?<!\xc3\xa9)(x)", rb"(\w)\B.", rb"(?=(a))\w+?c", b"$", b"(?m)$", b"^b", b"x*",
                    b"(?(?=ab)a|\xc3\xa9)", rb"\W(.)$", rb"(\R)+", b"(?:(a)|b)*c", b"(ab?)(?1)", b"c??(?!a)(b)?",
                    rb"[^\w\s]|\A(x)", rb"(\S+ ?)+\z"]
        pieces = [b"a", b"b", b"b", b"ab", b"c", b"x", b" ", b"\n", b"\r\n", b"\xc3\xa9", b"\xe2\x82\xac"]
        cases = []
        for _ in range(1000):
            subject = b"".join(rng.choices(pieces, k=rng.randrange(0, 60)))
            cases.append((rng.choice(patterns), subject, rng.randrange(0, len(subject) + 1),
                          rng.random() < 0.2))
        data = b"".join(record(kind, *case) for kind in "PSBs" for case in cases)
        for exe in (self.build("plain", "-DSEARCH_GNU"), self.sanitized(),
                    self.build("interpreter", "-DSEARCH_GNU", "-DSLOP_NO_PCRE2_JIT")):
            self.require_malformed_search(exe)
            lines = self.run_records(exe, data)
            self.assertEqual(len(lines), 4 * len(cases))
            for i, case in enumerate(cases * 2):
                want = i + (i >= len(cases)) * len(cases)
                with self.subTest(build=exe.name, pattern=case[0], size=len(case[1]), start=case[2]):
                    self.assertEqual(lines[want + len(cases)][1:], lines[want][1:])

    def require_malformed_search(self, exe):
        # PCRE2 10.34 added searches of subjects that hold malformed UTF-8.
        if self.run_records(exe, record("P", b"b", b"\xffb")) != [b"P 1:2 - -"]:
            self.skipTest("no PCRE2-8 library that searches malformed UTF-8")

    def test_pcre_empty_match_after_malformed_bytes_at_the_end(self):
        cases = (
            (b"$", b"caf\xe9", 0, b" 4:4 - -"), (rb"\z", b"caf\xe9", 1, b" 4:4 - -"),
            (b"(?m)$", b"a\ncaf\xe9", 0, b" 1:1 - - 6:6 - -"), (b"(x)?$", b"\xe2\x82", 0, b" 2:2 - -"),
            (b"(?=x)|$", b"a" * 900 + b"\xff", 0, b" 901:901 - -"), (b"$", b"\xc3\xa9\xa9", 0, b" 3:3 - -"),
            (b"f|$", b"f\x80\x80\x80\x80\x80", 0, b" 0:1 - - 6:6 - -"),
            # The malformed bytes themselves never match.
            (b"f.*$", b"caf\xe9", 0, b""), (b"(?<=f)$", b"caf\xe9", 0, b""), (b"^$", b"\xff", 0, b""),
            (b"(?<!f)$", b"caf\xe9", 0, b" 4:4 - -"), (b"x", b"caf\xe9", 0, b""),
            # \G stands for the offset where the search began.
            (rb"\G$", b"caf\xe9", 0, b""), (rb"\G$", b"caf\xe9", 4, b" 4:4 - -"),
            (b"$", b"caf\xc3\xa9", 0, b" 5:5 - -"), (b"$", b"caf\xe9\n", 0, b" 4:4 - - 5:5 - -"),
        )
        data = b"".join(record("P", *case[:3]) for case in cases)
        for exe in (self.build("plain", "-DSEARCH_GNU"), self.sanitized(),
                    self.build("interpreter", "-DSEARCH_GNU", "-DSLOP_NO_PCRE2_JIT")):
            self.require_malformed_search(exe)
            lines = self.run_records(exe, data)
            # Before 10.43, PCRE2 also lets \z match in front of malformed bytes.
            early = self.run_records(exe, record("P", rb"\z", b"caf\xe9", 0)) == [b"P 3:3 - - 4:4 - -"]
            for (pattern, subject, start, want), got in zip(cases, lines, strict=True):
                if early and pattern == rb"\z":
                    want = b" 3:3 - -" + want
                with self.subTest(build=exe.name, pattern=pattern, subject=subject[-6:], start=start):
                    self.assertEqual(got, b"P" + want)

    def test_pcre_find_all_bounds_repeated_utf8_checks(self):
        size = 512 * 1024
        exe = self.build("plain", "-DSEARCH_GNU")
        for engine in (exe, self.build("interpreter", "-DSEARCH_GNU", "-DSLOP_NO_PCRE2_JIT")):
            out = subprocess.check_output([engine, "work", "pcre", str(size)], timeout=30)
            if out.strip() == b"nopcre":
                self.skipTest("no PCRE2-8 library for this C target")
            count, _, _, validated = map(int, out.split())
            self.assertEqual(count, (size + 999) // 1000)
            self.assertLessEqual(validated, size * 3)
        # Lookahead always runs on the interpreter.
        self.require_malformed_search(exe)
        size = 64 * 1024
        out = subprocess.check_output([exe, "work", "pcre-ahead", str(size)], timeout=30)
        count, _, _, offered = map(int, out.split())
        self.assertEqual(count, size // 8)
        self.assertLessEqual(offered, count * 1024)
        # A search that finds nothing costs little more than one full pass.
        out = subprocess.check_output([exe, "work", "pcre-miss", str(size)], timeout=30)
        count, _, _, offered = map(int, out.split())
        self.assertEqual(count, 0)
        self.assertLessEqual(offered, size * 5 // 4)


# One part per process, so that they can run at the same time.
PARTS = ["bounds", "pairs", "0", "1", "2", "3"]


def run_lanes(*command):
    return subprocess.run(command, capture_output=True, timeout=300)


class LaneTests(unittest.TestCase):
    """The same checks for the lanes that this processor has and for the portable loops."""

    @unittest.skipUnless(sys.platform == "linux", "needs memmem and anonymous maps")
    def test_every_search_matches_its_definition(self):
        for name, flags in (("usual", []), ("portable", ["-U__AVX2__"]), ("native", ["-march=native"])):
            with self.subTest(build=name), tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(4) as pool:
                exe = Path(tmp) / "lanes"
                try:
                    build_c(exe, LANES, *STRICT, *flags, timeout=120)
                except subprocess.CalledProcessError:
                    # GCC and Clang have no native option for RISC-V, where the usual build is the best one.
                    if name != "native":
                        raise
                    continue
                for part, run in zip(PARTS, pool.map(lambda part: run_lanes(exe, part), PARTS)):
                    with self.subTest(part=part):
                        self.assertEqual((run.returncode, run.stdout[:4], run.stderr), (0, b"same", b""), run.stdout)
                for side in ["touch"], ["touch", "before"]:
                    self.assertEqual(run_lanes(exe, *side).returncode, -signal.SIGSEGV)


# The vector version matters to QEMU 8, which otherwise warns about it.
WITHOUT, VECTORS = "rv64,v=false", "rv64,v=true,vext_spec=v1.0,vlen="


def vector_functions(assembly):
    """The functions in which a compiler put vector instructions, and whether any of them asks Linux something."""
    found, name = set(), None
    for line in assembly.splitlines():
        if kind := re.match(r"\s*\.type\s+([\w.$]+),\s*@function", line):
            name = kind[1].split(".")[0]
        elif re.match(r"\s+v[a-z]", line):
            found.add(name)
    return found, bool(re.search(r"^\s+ecall\b", assembly, re.M))


@unittest.skipUnless(ZIG and shutil.which("qemu-riscv64"), "needs Zig and QEMU for RISC-V")
class RegisterSizeTests(unittest.TestCase):
    """A RISC-V program only finds out how many bits a vector register has when it runs, or whether there are any."""

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        compiler = shlex.join([ZIG, "cc", "-target", "riscv64-linux-musl", "-static"])
        self.enterContext(patch.dict(os.environ, CC=compiler, ZIG_LOCAL_CACHE_DIR=str(self.work)))

    def headers(self, name, file, old, new):
        """A copy of the headers with one change."""
        folder = self.work / name
        shutil.copytree(HERE, folder, ignore=lambda _, names: [n for n in names if not n.endswith(".h")])
        text = (folder / file).read_text()
        self.assertEqual(text.count(old), 1, (file, old))
        (folder / file).write_text(text.replace(old, new))
        # The compiler looks here before any folder after -I.
        return ["-iquote", folder]

    def test_every_search_at_every_size(self):
        # Bits past the requested length can hold anything. Also set them all, as some processors do.
        extra = ("", ",rvv_ta_all_1s=true,rvv_ma_all_1s=true")
        vectors = [f"{VECTORS}{bits}{ones}" for bits in (128, 256, 512, 1024) for ones in extra]
        # The second is how release archives are built. The same file has to work on both kinds of processor.
        for name, cpus in ("baseline_rv64+v", vectors), ("baseline_rv64", [WITHOUT, *vectors]):
            exe = self.work / name
            build_c(exe, LANES, "-mcpu=" + name, *STRICT, timeout=120)
            needs = subprocess.check_output(["readelf", "-A", exe], text=True, env=dict(os.environ, LC_ALL="C"))
            arch = re.search(r'Tag_RISCV_arch: "(\w+)"', needs)[1].split("_")
            self.assertEqual(any(re.match(r"v\d|zv", part) for part in arch), name.endswith("+v"), arch)
            jobs = [(cpu, part) for cpu in cpus for part in PARTS]
            with ThreadPoolExecutor() as pool:
                runs = pool.map(lambda job: run_lanes("qemu-riscv64", "-cpu", job[0], exe, job[1]), jobs)
                for (cpu, part), run in zip(jobs, runs):
                    with self.subTest(build=name, cpu=cpu, part=part):
                        answer = b"same\n" if cpu == WITHOUT else b"same with vectors\n"
                        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, answer, b""))
            for side in ["touch"], ["touch", "before"]:
                self.assertEqual(run_lanes("qemu-riscv64", "-cpu", cpus[0], exe, *side).returncode, -signal.SIGSEGV)

    def test_a_bug_in_any_vector_loop_shows_only_with_vectors(self):
        # Otherwise a program that never leaves its scalar loops would pass everything above.
        plants = [("pcre.h", "slop_has_rvv() && sl_is_ascii(window)", "slop_has_rvv() && !sl_is_ascii(window)")]
        for file in "byte_search.h", "system.h", "marks.h":
            for body in re.findall(r"^SLOP_RVV .*?^}", (HERE / file).read_text(), re.M | re.S):
                # Return a wrong answer at the end, or read one byte too many.
                wrong = re.sub(r"return (?=[^;]*;\n}$)", "return ~", body)
                longer, count = re.subn(r"(__riscv_vsetvl_e8m4\([^)]*)\)|left < 64 \? left :",
                                        lambda m: m[1] + " + 1)" if m[1] else "left < 64 ? left + 1 :", body)
                self.assertNotEqual(wrong, body)
                self.assertEqual(count, 1, body)
                plants += [(file, body, wrong), (file, body, longer)]
        self.assertEqual(len(plants), 1 + 2 * 9)

        def check(job):
            at, plant = job
            exe = self.work / f"planted{at}"
            build_c(exe, LANES, *self.headers(f"headers{at}", *plant), *STRICT, timeout=120)
            return [run_lanes("qemu-riscv64", "-cpu", cpu, exe, "bounds") for cpu in (WITHOUT, VECTORS + "128", VECTORS + "1024")]

        with ThreadPoolExecutor() as pool:
            for plant, (scalar, *vector) in zip(plants, pool.map(check, enumerate(plants))):
                with self.subTest(file=plant[0], code=plant[2]):
                    self.assertEqual((scalar.returncode, scalar.stdout, scalar.stderr), (0, b"same\n", b""))
                    for run in vector:
                        self.assertIn(run.returncode, (1, -signal.SIGSEGV), run.stdout)

    def test_any_doubt_means_no_vectors(self):
        # Put other answers in the place of Linux's. Every one that isn't a clear yes has to keep the program scalar.
        text = (HERE / "rvv.h").read_text()
        ask = re.search(r"^static inline long slop_rvv_ask\(.*?^}", text, re.M | re.S)[0]
        fake = """static long fake_result, fake_key, fake_value, fake_control, fake_calls;
static inline long slop_rvv_ask(long number, long first, long second) {
    ++fake_calls;
    if (number == 167) return first == 70 && !second ? fake_control : -22;
    if (number != 258 || second != 1 || *(int64_t *)first != 4) return -38;
    ((int64_t *)first)[0] = fake_key;
    ((int64_t *)first)[1] = fake_value;
    return fake_result;
}"""
        source = rb"""
#include "runtime.h"
#include "rvv.h"
int main(int argc, char **argv) {
    if (argc != 5) return 3;
    fake_result = atol(argv[1]), fake_key = atol(argv[2]), fake_value = atol(argv[3]), fake_control = atol(argv[4]);
    bool first = slop_has_rvv();
    long calls = fake_calls;
    // The program asks only once.
    return slop_has_rvv() != first || fake_calls != calls ? 4 : first;
}
"""
        exe = self.work / "answers"
        build_c(exe, source, *self.headers("answers.headers", "rvv.h", ask, fake), *STRICT, timeout=120)
        # Linux's result, the key and value it leaves behind, and whether this process may use vectors.
        # The last can be 2 for yes, 1 for no or an error. Its higher bits are about other programs.
        for answers, wanted in (((0, 4, 4, 2), 1), ((0, 4, -1, 2), 1), ((0, 4, 4, 2 | 4), 1), ((0, 4, 4, -22), 1),
                                ((0, 4, 4, 1), 0), ((0, 4, 4, 1 | 8 | 16), 0), ((0, 4, ~4, 2), 0), ((0, 4, 0, 2), 0),
                                ((0, -1, 4, 2), 0), ((-38, 4, 4, 2), 0), ((-22, 4, 4, 2), 0), ((1, 4, 4, 2), 0)):
            with self.subTest(answers=answers):
                run = run_lanes("qemu-riscv64", "-cpu", WITHOUT, exe, *map(str, answers))
                self.assertEqual((run.returncode, run.stderr), (wanted, b""))

    def test_only_the_vector_loops_hold_vector_instructions(self):
        compilers = [[ZIG, "cc", "-target", "riscv64-linux-musl", "-mcpu=baseline_rv64"]]
        if gcc := shutil.which("riscv64-linux-gnu-gcc"):
            compilers.append([gcc, "-march=rv64gc"])
        # Checked machine code has to stay free of vectors and questions to Linux.
        checked = ("SLOP_VERIFIED_COMMAND", "SLOP_VERIFIED_LIBRARY")
        loops = set(re.findall(r"^SLOP_RVV \w+ (\w+)\(", "".join(
            (HERE / file).read_text() for file in ("byte_search.h", "system.h", "marks.h")), re.M))
        for compiler in compilers:
            def assembly(source, *flags):
                # Zig takes a dash for the name of a file.
                out = self.work / "code.s"
                subprocess.run([*compiler, "-std=c11", "-I", HERE, *flags, "-S", "-x", "c", "-", "-o", out],
                               input=source, check=True, timeout=120)
                return out.read_text()

            # GCC 13 can't build these loops for some processors only.
            able = b"yes" in subprocess.run([*compiler, "-E", "-x", "c", "-"], capture_output=True, check=True, input=(
                b"#if __clang_major__ >= 19 || !defined(__clang__) && __GNUC__ >= 14\nyes\n#endif\n")).stdout
            for level in "-O0", "-O2", "-O3":
                with self.subTest(compiler=compiler[0], level=level):
                    self.assertEqual(vector_functions(assembly(LANES, level)), (loops if able else set(), able))
            for macro in checked:
                with self.subTest(compiler=compiler[0], macro=macro):
                    source = b"#include \"runtime.h\"\n#include \"rvv.h\"\n#ifdef SLOP_RVV\n#error vectors\n#endif\nint main(void) { return 0; }\n"
                    self.assertEqual(vector_functions(assembly(source, "-D" + macro)), (set(), False))


if __name__ == "__main__":
    unittest.main()
