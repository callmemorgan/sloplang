#ifndef SLOP_WIN32_REGEX_H
#define SLOP_WIN32_REGEX_H

// POSIX extended regular expressions and fnmatch for a C library without
// them. The grammar, the errors and the choice among captures follow glibc
// in the C locale, with matching on bytes. test_win32_regex.py compiles this
// file on Linux and compares it with glibc.
//
// A pattern becomes a program of small instructions. Without back references
// a lazy DFA finds the leftmost-longest match and a second pass over that
// match alone finds its groups, so time is linear in the text. A pattern with
// back references needs a search instead. It stops with an error at a limit.
#include <limits.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

enum { SLOP_RE_ICASE = 2, SLOP_RE_NOTBOL = 1, SLOP_RE_NOTEOL = 2 };
enum {
    SLOP_RE_OK, SLOP_RE_NOMATCH, SLOP_RE_BADPAT, SLOP_RE_ECOLLATE, SLOP_RE_ECTYPE, SLOP_RE_EESCAPE,
    SLOP_RE_ESUBREG, SLOP_RE_EBRACK, SLOP_RE_EPAREN, SLOP_RE_EBRACE, SLOP_RE_BADBR, SLOP_RE_ERANGE,
    SLOP_RE_ESPACE, SLOP_RE_BADRPT, SLOP_RE_EEND, SLOP_RE_ESIZE
};
enum { SLOP_RE_DUP_MAX = 32767, SLOP_RE_MAX_CODE = 1 << 22, SLOP_RE_SLOTS = 32 };

typedef struct { ptrdiff_t rm_so, rm_eo; } SlopReMatch;
typedef struct { uint8_t bits[32]; } SlopReSet;

// A list node holds its first child. Siblings are linked in order.
typedef enum { RE_EMPTY, RE_CHARS, RE_WHERE, RE_BACK, RE_GROUP, RE_SEQUENCE, RE_CHOICE, RE_REPEAT } SlopReKind;
typedef struct {
    SlopReKind kind;
    uint32_t child, next, value;
    int min, max;
} SlopReNode;

typedef enum { RE_SET, RE_SPLIT, RE_LOOP, RE_SAVE, RE_AT, RE_REF, RE_MATCH } SlopReOp;
typedef struct { SlopReOp op; uint32_t x, y; } SlopReInst;

// What holds at one position. An assertion names the bits it needs.
enum {
    RE_BEGIN = 1, RE_BOL = 2, RE_END = 4, RE_EOL = 8, RE_LEFT_WORD = 16, RE_RIGHT_WORD = 32
};
enum { AT_BOL, AT_EOL, AT_BEGIN, AT_END, AT_WORD_START, AT_WORD_END, AT_BOUNDARY, AT_INSIDE };

struct SlopReWork;
typedef struct SlopRegex {
    SlopReInst *code;
    SlopReSet *sets;
    uint32_t count, set_count, groups, refs; // refs has bit n for \n.
    uint8_t classes[256], sample[256];
    uint32_t class_count;
    uint8_t first[256];
    bool fold, nullable, anchored;
    uint32_t context; // The left context that some assertion looks at.
    _Atomic(struct SlopReWork *) work[SLOP_RE_SLOTS];
} SlopRegex;

typedef struct { size_t re_nsub; SlopRegex *impl; } SlopRegexT;

static inline bool slop_re_has(const SlopReSet *set, uint8_t c) { return set->bits[c >> 3] >> (c & 7) & 1; }
static inline void slop_re_add(SlopReSet *set, uint8_t c) { set->bits[c >> 3] |= (uint8_t)(1 << (c & 7)); }
static inline bool slop_re_word(uint8_t c) {
    return (c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || c == '_';
}
static inline uint8_t slop_re_fold(uint8_t c) { return c >= 'A' && c <= 'Z' ? (uint8_t)(c + 32) : c; }

// Character classes of the C locale, never of the process.
static bool slop_re_class(const char *name, size_t n, SlopReSet *set) {
    static const char *const names[] = {"alpha", "digit", "alnum", "upper", "lower", "space", "blank",
                                        "punct", "print", "graph", "cntrl", "xdigit"};
    size_t k = 0;
    while (k < 12 && (strlen(names[k]) != n || memcmp(names[k], name, n))) ++k;
    if (k == 12) return false;
    for (int c = 0; c < 128; ++c) {
        bool digit = c >= '0' && c <= '9', upper = c >= 'A' && c <= 'Z', lower = c >= 'a' && c <= 'z';
        bool graph = c > 32 && c < 127, alpha = upper || lower;
        const bool in[] = {alpha, digit, alpha || digit, upper, lower, c == ' ' || (c >= 9 && c <= 13),
                           c == ' ' || c == '\t', graph && !alpha && !digit, graph || c == ' ', graph,
                           c < 32 || c == 127, digit || (c >= 'A' && c <= 'F') || (c >= 'a' && c <= 'f')};
        if (in[k]) slop_re_add(set, (uint8_t)c);
    }
    return true;
}

typedef struct {
    const uint8_t *s;
    size_t n, i;
    SlopRegex *re;
    SlopReNode *nodes;
    uint32_t count, cap, code_cap, set_cap, depth;
    uint32_t completed;
    int error;
} SlopReParse;

static void *slop_re_grow(void *data, uint32_t *cap, size_t size) {
    uint32_t wanted = *cap ? *cap * 2 : 32;
    if (wanted > 1u << 27) return NULL;
    void *next = realloc(data, wanted * size);
    if (next) *cap = wanted;
    return next;
}

// Node zero is the shared empty expression. It also reports a failure.
static uint32_t slop_re_fail(SlopReParse *p, int error) {
    if (!p->error) p->error = error;
    return 0;
}

static uint32_t slop_re_node(SlopReParse *p, SlopReKind kind, uint32_t child, uint32_t value) {
    if (p->count == p->cap) {
        SlopReNode *nodes = slop_re_grow(p->nodes, &p->cap, sizeof *nodes);
        if (!nodes) return slop_re_fail(p, SLOP_RE_ESPACE);
        p->nodes = nodes;
    }
    p->nodes[p->count] = (SlopReNode){.kind = kind, .child = child, .value = value};
    return p->count++;
}

static uint32_t slop_re_chars(SlopReParse *p, SlopReSet set) {
    SlopRegex *re = p->re;
    if (re->fold)
        for (int c = 'a'; c <= 'z'; ++c)
            if (slop_re_has(&set, (uint8_t)c) || slop_re_has(&set, (uint8_t)(c - 32))) {
                slop_re_add(&set, (uint8_t)c);
                slop_re_add(&set, (uint8_t)(c - 32));
            }
    uint32_t k = re->set_count;
    while (k && memcmp(&re->sets[k - 1], &set, sizeof set)) --k;
    if (!k) {
        if (re->set_count == p->set_cap) {
            SlopReSet *sets = slop_re_grow(re->sets, &p->set_cap, sizeof *sets);
            if (!sets) return slop_re_fail(p, SLOP_RE_ESPACE);
            re->sets = sets;
        }
        re->sets[re->set_count++] = set;
        k = re->set_count;
    }
    return slop_re_node(p, RE_CHARS, 0, k - 1);
}

static uint32_t slop_re_literal(SlopReParse *p, uint8_t c) {
    SlopReSet set = {{0}};
    slop_re_add(&set, c);
    return slop_re_chars(p, set);
}

static void slop_re_invert(SlopReSet *set) {
    for (int i = 0; i < 32; ++i) set->bits[i] ^= 0xff;
}

// One member of a bracket expression. A name between [: and :] comes back in
// name. Every other member is a single byte in the C locale.
enum { BRACKET_BYTE, BRACKET_SYMBOL, BRACKET_EQUAL, BRACKET_CLASS };
typedef struct { int kind; uint8_t byte; size_t name, len; } SlopReMember;

static int slop_re_member(SlopReParse *p, SlopReMember *out, bool dash) {
    uint8_t c = p->s[p->i], mark = p->i + 1 < p->n ? p->s[p->i + 1] : 0;
    if (c == '[' && (mark == '.' || mark == '=' || mark == ':')) {
        *out = (SlopReMember){mark == '.' ? BRACKET_SYMBOL : mark == '=' ? BRACKET_EQUAL : BRACKET_CLASS,
                              0, p->i + 2, 0};
        size_t at = p->i + 2;
        for (; at + 1 < p->n && (p->s[at] != mark || p->s[at + 1] != ']'); ++at) {}
        out->len = at - out->name;
        if (at + 1 >= p->n || out->len >= 32) return SLOP_RE_EBRACK;
        if (out->kind != BRACKET_CLASS) {
            if (out->len == 1) out->byte = p->s[out->name];
            else return SLOP_RE_ECOLLATE;
        }
        p->i = at + 2;
        return 0;
    }
    // A dash is an ordinary member only at either end.
    if (c == '-' && !dash && p->i + 1 < p->n && p->s[p->i + 1] != ']') return SLOP_RE_ERANGE;
    ++p->i;
    *out = (SlopReMember){.kind = BRACKET_BYTE, .byte = c};
    return 0;
}

static uint32_t slop_re_bracket(SlopReParse *p) {
    SlopReSet set = {{0}};
    bool invert = ++p->i < p->n && p->s[p->i] == '^';
    if (invert) ++p->i;
    for (bool first = true; first || p->i >= p->n || p->s[p->i] != ']'; first = false) {
        if (p->i >= p->n) return slop_re_fail(p, first ? SLOP_RE_BADPAT : SLOP_RE_EBRACK);
        SlopReMember a, b;
        int error = slop_re_member(p, &a, first);
        if (error) return slop_re_fail(p, error);
        bool range = a.kind != BRACKET_CLASS && a.kind != BRACKET_EQUAL &&
                     p->i < p->n && p->s[p->i] == '-' && (p->i + 1 >= p->n || p->s[p->i + 1] != ']');
        if (range) {
            if (++p->i >= p->n) return slop_re_fail(p, SLOP_RE_EBRACK);
            error = slop_re_member(p, &b, true);
            if (error) return slop_re_fail(p, error);
            if (b.kind == BRACKET_CLASS || b.kind == BRACKET_EQUAL || a.byte > b.byte)
                return slop_re_fail(p, SLOP_RE_ERANGE);
            for (unsigned c = a.byte; c <= b.byte; ++c) slop_re_add(&set, (uint8_t)c);
        } else if (a.kind == BRACKET_CLASS) {
            if (!slop_re_class((const char *)p->s + a.name, a.len, &set)) return slop_re_fail(p, SLOP_RE_ECTYPE);
        } else slop_re_add(&set, a.byte);
    }
    ++p->i;
    if (invert) {
        // Fold before inverting, so that [^a] also leaves out A.
        for (int c = 'a'; p->re->fold && c <= 'z'; ++c)
            if (slop_re_has(&set, (uint8_t)c) || slop_re_has(&set, (uint8_t)(c - 32))) {
                slop_re_add(&set, (uint8_t)c);
                slop_re_add(&set, (uint8_t)(c - 32));
            }
        slop_re_invert(&set);
    }
    return slop_re_chars(p, set);
}

// Read one number of an interval. -1 means there was none and -2 that it is
// malformed. Like glibc, accept a backslash before a digit or a comma.
static int slop_re_number(SlopReParse *p, int *stop) {
    int n = -1;
    for (;;) {
        if (p->i >= p->n) { *stop = 0; return -2; }
        uint8_t c = p->s[p->i++];
        bool plain = true;
        if (c == '}') { *stop = '}'; return n; }
        if (c == '\\') {
            if (p->i < p->n) c = p->s[p->i++];
            plain = !(c >= '1' && c <= '9') && !(c && strchr("\\<>bBwWsS`'", c));
        }
        if (c == ',') { *stop = ','; return n; }
        if (!plain || c < '0' || c > '9' || n == -2) n = -2;
        else n = n < 0 ? c - '0' : n * 10 + c - '0';
        if (n > SLOP_RE_DUP_MAX) n = SLOP_RE_DUP_MAX + 1;
    }
}

static uint32_t slop_re_choice(SlopReParse *p);

static uint32_t slop_re_atom(SlopReParse *p) {
    uint8_t c = p->s[p->i];
    uint32_t node = 0;
    int where = -1;
    if (c == '(') {
        uint32_t number = ++p->re->groups;
        ++p->i;
        ++p->depth;
        uint32_t inside = slop_re_choice(p);
        --p->depth;
        if (p->error) return 0;
        if (p->i >= p->n) return slop_re_fail(p, SLOP_RE_EPAREN);
        ++p->i;
        if (number < 10) p->completed |= 1u << number;
        node = slop_re_node(p, RE_GROUP, inside, number);
    } else if (c == '[') {
        node = slop_re_bracket(p);
    } else if (c == '*' || c == '+' || c == '?' || c == '{') {
        return slop_re_fail(p, SLOP_RE_BADRPT);
    } else if (c == '.') {
        SlopReSet set = {{1}}; // Everything except NUL, even a newline.
        slop_re_invert(&set);
        node = slop_re_chars(p, set);
        ++p->i;
    } else if (c == '^' || c == '$') {
        where = c == '^' ? AT_BOL : AT_EOL;
        ++p->i;
    } else if (c == '\\') {
        if (p->i + 1 >= p->n) return slop_re_fail(p, SLOP_RE_EESCAPE);
        c = p->s[p->i + 1];
        p->i += 2;
        static const char marks[] = "^$`'<>bB";
        const char *mark = c && c != '^' && c != '$' ? strchr(marks, c) : NULL;
        if (c >= '1' && c <= '9') {
            if (!(p->completed >> (c - '0') & 1)) return slop_re_fail(p, SLOP_RE_ESUBREG);
            p->re->refs |= 1u << (c - '0');
            node = slop_re_node(p, RE_BACK, 0, c - '0');
        } else if (mark) {
            where = (int)(mark - marks);
        } else if (c == 'w' || c == 'W' || c == 's' || c == 'S') {
            SlopReSet set = {{0}};
            if (c == 's' || c == 'S') slop_re_class("space", 5, &set);
            else {
                slop_re_class("alnum", 5, &set);
                slop_re_add(&set, '_');
            }
            if (c == 'W' || c == 'S') slop_re_invert(&set);
            node = slop_re_chars(p, set);
        } else node = slop_re_literal(p, c);
    } else {
        node = slop_re_literal(p, c);
        ++p->i;
    }
    // A repeat cannot follow an assertion.
    if (where >= 0) return slop_re_node(p, RE_WHERE, 0, (uint32_t)where);
    while (!p->error && p->i < p->n && strchr("*+?{", p->s[p->i]) && p->s[p->i]) {
        c = p->s[p->i++];
        int min = c == '+', max = c == '?' ? 1 : -1, stop = '}';
        if (c == '{') {
            min = slop_re_number(p, &stop);
            if (min == -1 && stop != ',') return slop_re_fail(p, SLOP_RE_BADBR);
            if (min == -1) min = 0;
            max = min == -2 ? -2 : stop == '}' ? min : slop_re_number(p, &stop);
            if (min == -2 || max == -2) return slop_re_fail(p, stop ? SLOP_RE_BADBR : SLOP_RE_EBRACE);
            if (stop != '}' || (max != -1 && min > max)) return slop_re_fail(p, SLOP_RE_BADBR);
            if ((max == -1 ? min : max) > SLOP_RE_DUP_MAX) return slop_re_fail(p, SLOP_RE_ESIZE);
        }
        if (!node) continue;
        if (!max) { node = 0; continue; }
        node = slop_re_node(p, RE_REPEAT, node, 0);
        if (p->error) return 0;
        p->nodes[node].min = min;
        p->nodes[node].max = max;
    }
    return p->error ? 0 : node;
}

static uint32_t slop_re_choice(SlopReParse *p) {
    // One alternative cannot refer to a group of another.
    uint32_t head = 0, last = 0, before = p->completed, completed = before;
    for (;;) {
        p->completed = before;
        uint32_t row = slop_re_node(p, RE_SEQUENCE, 0, 0), tail = 0;
        while (!p->error && p->i < p->n && p->s[p->i] != '|' && !(p->depth && p->s[p->i] == ')')) {
            uint32_t item = slop_re_atom(p);
            if (!item) continue;
            if (tail) p->nodes[tail].next = item;
            else p->nodes[row].child = item;
            tail = item;
        }
        if (p->error) return 0;
        completed |= p->completed;
        if (last) p->nodes[last].next = row;
        else head = row;
        last = row;
        if (p->i >= p->n || p->s[p->i] != '|') break;
        ++p->i;
    }
    p->completed = completed;
    return head == last ? head : slop_re_node(p, RE_CHOICE, head, 0);
}

static uint32_t slop_re_put(SlopReParse *p, SlopReOp op, uint32_t x, uint32_t y) {
    SlopRegex *re = p->re;
    if (re->count == p->code_cap) {
        SlopReInst *code = re->count < SLOP_RE_MAX_CODE ? slop_re_grow(re->code, &p->code_cap, sizeof *code) : NULL;
        if (!code) return slop_re_fail(p, SLOP_RE_ESPACE);
        re->code = code;
    }
    re->code[re->count] = (SlopReInst){op, x, y};
    return re->count++;
}

// Recursion is as deep as groups and stacked repeats nest. The caller
// bounds both. Control falls through to the next instruction at the end.
// An optional group gets a mark for slop_re_save. glibc copies a part once for
// each repeat and loses the marks inside every copy but the first.
static void slop_re_emit(SlopReParse *p, uint32_t at, bool optional, bool copied) {
    SlopRegex *re = p->re;
    SlopReNode node = p->nodes[at];
    if (p->error) return;
    if (node.kind == RE_CHARS) slop_re_put(p, RE_SET, node.value, 0);
    else if (node.kind == RE_WHERE) slop_re_put(p, RE_AT, node.value, 0);
    else if (node.kind == RE_BACK) slop_re_put(p, RE_REF, node.value, 0);
    else if (node.kind == RE_GROUP) {
        slop_re_put(p, RE_SAVE, 2 * node.value, 0);
        slop_re_emit(p, node.child, false, copied);
        slop_re_put(p, RE_SAVE, 2 * node.value + 1, optional);
    } else if (node.kind == RE_SEQUENCE) {
        for (uint32_t i = node.child; i; i = p->nodes[i].next) slop_re_emit(p, i, false, copied);
    } else if (node.kind == RE_CHOICE) {
        // Each finished choice jumps to the end. Chain the jumps through y.
        // Like glibc, prefer every other choice to an empty one.
        uint32_t jumps = UINT32_MAX, left = 0;
        bool empty = false;
        for (uint32_t i = node.child; i; i = p->nodes[i].next) {
            if (p->nodes[i].child) ++left;
            else empty = true;
        }
        for (uint32_t i = node.child; i && !p->error; i = p->nodes[i].next) {
            if (!p->nodes[i].child) continue;
            bool more = --left || empty;
            uint32_t split = more ? slop_re_put(p, RE_SPLIT, re->count + 1, 0) : 0;
            slop_re_emit(p, i, false, copied);
            if (!more || p->error) break;
            jumps = slop_re_put(p, RE_SPLIT, UINT32_MAX, jumps);
            re->code[split].y = re->count;
        }
        while (!p->error && jumps != UINT32_MAX) {
            uint32_t next = re->code[jumps].y;
            re->code[jumps].x = re->code[jumps].y = re->count;
            jumps = next;
        }
    } else if (node.kind == RE_REPEAT) {
        for (int i = 0; i < node.min && !p->error; ++i) slop_re_emit(p, node.child, false, copied || i);
        if (node.max < 0) {
            uint32_t loop = slop_re_put(p, RE_SPLIT, re->count + 1, 0);
            slop_re_emit(p, node.child, !copied, copied || node.min);
            slop_re_put(p, RE_LOOP, loop, 0);
            if (!p->error) re->code[loop].y = re->count;
            return;
        }
        // (((a)?a)?a)? needs no jump, and greedily prefers more copies.
        int extra = node.max - node.min;
        uint32_t first = re->count;
        for (int i = 0; i < extra && !p->error; ++i) slop_re_put(p, RE_SPLIT, re->count + 1, 0);
        for (int i = extra; i-- && !p->error;) {
            slop_re_emit(p, node.child, !copied && i == extra - 1, copied || node.min || i < extra - 1);
            if (!p->error) re->code[first + (uint32_t)i].y = re->count;
        }
    }
}

static inline bool slop_re_holds(uint32_t where, uint32_t context) {
    bool left = (context & RE_LEFT_WORD) != 0, right = (context & RE_RIGHT_WORD) != 0;
    switch (where) {
    case AT_BOL: return (context & RE_BOL) != 0;
    case AT_EOL: return (context & RE_EOL) != 0;
    case AT_BEGIN: return (context & RE_BEGIN) != 0;
    case AT_END: return (context & RE_END) != 0;
    case AT_WORD_START: return !left && right;
    case AT_WORD_END: return left && !right;
    case AT_BOUNDARY: return left != right;
    default: return left == right;
    }
}

// Bytes that every set treats alike share one column of the DFA.
static void slop_re_split_classes(SlopRegex *re, const SlopReSet *set) {
    int fresh[256];
    for (int i = 0; i < 256; ++i) fresh[i] = -1;
    bool outside[256] = {false};
    for (int c = 0; c < 256; ++c) if (!slop_re_has(set, (uint8_t)c)) outside[re->classes[c]] = true;
    for (int c = 0; c < 256; ++c) {
        uint8_t k = re->classes[c];
        if (!slop_re_has(set, (uint8_t)c) || !outside[k]) continue;
        if (fresh[k] < 0) fresh[k] = (int)re->class_count++;
        re->classes[c] = (uint8_t)fresh[k];
    }
}

// All memory of one search. A pattern can serve several threads, each with
// its own copy. The copies wait in the pattern between searches.
typedef struct { uint32_t pc; size_t start; } SlopReThread;
typedef struct { uint32_t pc, slot; size_t old; } SlopReStep;
typedef struct { uint32_t at, len, context; bool open; } SlopReState;
typedef struct SlopReWork {
    uint32_t *seen, *step_seen, mark, step_mark;
    SlopReStep *stack;
    size_t stack_cap;
    uint32_t *reached; // The closure of the current set, in order.
    size_t reached_len;
    SlopReThread *now, *next;
    // The DFA. A transition holds the number of a state and whether the
    // state before it accepts. Zero is a transition not yet built.
    SlopReState *states;
    uint32_t *pool, *edges, *table, *list;
    uint32_t state_count, state_cap, pool_len, pool_cap, table_mask;
    unsigned resets;
} SlopReWork;

static void slop_re_free_work(SlopReWork *w) {
    if (!w) return;
    void *parts[] = {w->seen, w->step_seen, w->stack, w->reached, w->now, w->next, w->states,
                     w->pool, w->edges, w->table, w->list, w};
    for (size_t i = 0; i < sizeof parts / sizeof *parts; ++i) free(parts[i]);
}

static SlopReWork *slop_re_new_work(const SlopRegex *re) {
    SlopReWork *w = calloc(1, sizeof *w);
    size_t n = re->count;
    if (w && (w->seen = calloc(n, sizeof *w->seen)) && (w->step_seen = calloc(n, sizeof *w->step_seen)) &&
        (w->reached = malloc(n * sizeof *w->reached)) && (w->list = malloc(n * sizeof *w->list))) return w;
    slop_re_free_work(w);
    return NULL;
}

static inline _Atomic(SlopReWork *) *slop_re_slot(SlopRegex *re) {
#ifdef _WIN32
    size_t id = GetCurrentThreadId() / 4;
#else
    size_t id = (size_t)pthread_self() >> 12;
#endif
    return &re->work[id % SLOP_RE_SLOTS];
}

static inline bool slop_re_push(SlopReWork *w, size_t *depth, SlopReStep step) {
    if (*depth == w->stack_cap) {
        size_t cap = w->stack_cap ? w->stack_cap * 2 : 64;
        SlopReStep *stack = cap > SIZE_MAX / 2 / sizeof *stack ? NULL : realloc(w->stack, cap * sizeof *stack);
        if (!stack) return false;
        w->stack = stack;
        w->stack_cap = cap;
    }
    w->stack[(*depth)++] = step;
    return true;
}

static inline void slop_re_new_mark(uint32_t *mark, uint32_t *seen, size_t n) {
    if (!++*mark) {
        memset(seen, 0, n * sizeof *seen);
        *mark = 1;
    }
}

// Follow everything that consumes no input, in order of preference, and
// append what is left to reached. Each instruction is reached only once at
// one position. An iteration that matched nothing leaves its loop.
static bool slop_re_close(const SlopRegex *re, SlopReWork *w, uint32_t pc, uint32_t context) {
    size_t depth = 0;
    for (;;) {
        if (w->seen[pc] == w->mark) {
            if (!depth) return true;
            pc = w->stack[--depth].pc;
            continue;
        }
        w->seen[pc] = w->mark;
        const SlopReInst *in = re->code + pc;
        switch (in->op) {
        case RE_SPLIT:
            if (!slop_re_push(w, &depth, (SlopReStep){.pc = in->y})) return false;
            pc = in->x;
            continue;
        case RE_LOOP:
            pc = w->seen[in->x] == w->mark ? re->code[in->x].y : in->x;
            continue;
        case RE_SAVE:
            ++pc;
            continue;
        case RE_AT:
            if (slop_re_holds(in->x, context)) { ++pc; continue; }
            break;
        default:
            w->reached[w->reached_len++] = pc;
        }
        if (!depth) return true;
        pc = w->stack[--depth].pc;
    }
}

static int slop_re_order(const void *a, const void *b) {
    uint32_t x = *(const uint32_t *)a, y = *(const uint32_t *)b;
    return (x > y) - (x < y);
}

enum { RE_DFA_STATES = 4096, RE_DFA_POOL = 1 << 20, RE_LACKS_MEMORY = -2, RE_GAVE_UP = -1 };

static void slop_re_reset(SlopReWork *w) {
    w->state_count = w->pool_len = 0;
    if (w->table) memset(w->table, 0, (w->table_mask + 1) * sizeof *w->table);
}

// Find or add the state whose instructions are in list. Returns its number,
// counted from one, or zero without memory.
static uint32_t slop_re_state(const SlopRegex *re, SlopReWork *w, uint32_t n, uint32_t context, bool open) {
    uint32_t hash = context * 31 + open;
    for (uint32_t i = 0; i < n; ++i) hash = (hash ^ w->list[i]) * 16777619u;
    hash ^= hash >> 15;
    if (!w->table) {
        w->table_mask = 2 * RE_DFA_STATES - 1;
        w->table = calloc(w->table_mask + 1, sizeof *w->table);
        if (!w->table) return 0;
    }
    uint32_t slot = hash & w->table_mask;
    for (; w->table[slot]; slot = (slot + 1) & w->table_mask) {
        const SlopReState *s = w->states + w->table[slot] - 1;
        if (s->len == n && s->context == context && s->open == open &&
            !memcmp(w->pool + s->at, w->list, n * sizeof *w->list)) return w->table[slot];
    }
    size_t width = re->class_count + 2;
    if (w->state_count == w->state_cap) {
        uint32_t cap = w->state_cap ? w->state_cap * 2 : 16;
        SlopReState *states = realloc(w->states, cap * sizeof *states);
        if (states) w->states = states;
        uint32_t *edges = realloc(w->edges, cap * width * sizeof *edges);
        if (edges) w->edges = edges;
        if (!states || !edges) return 0;
        w->state_cap = cap;
    }
    while (w->pool_cap - w->pool_len < n) {
        uint32_t cap = w->pool_cap ? w->pool_cap * 2 : 256;
        uint32_t *pool = realloc(w->pool, cap * sizeof *pool);
        if (!pool) return 0;
        w->pool = pool;
        w->pool_cap = cap;
    }
    memcpy(w->pool + w->pool_len, w->list, n * sizeof *w->list);
    w->states[w->state_count] = (SlopReState){w->pool_len, n, context, open};
    memset(w->edges + w->state_count * width, 0, width * sizeof *w->edges);
    w->pool_len += n;
    w->table[slot] = ++w->state_count;
    return w->state_count;
}

// Build one transition. Column class_count is the end of the text, and the
// one after it an end that $ does not match.
static uint32_t slop_re_edge(const SlopRegex *re, SlopReWork *w, uint32_t *from, uint32_t column) {
    SlopReState state = w->states[*from - 1];
    bool end = column >= re->class_count;
    uint8_t c = end ? 0 : re->sample[column];
    uint32_t context = state.context;
    if (end) context |= RE_END | (column == re->class_count ? RE_EOL : 0);
    else if (slop_re_word(c)) context |= RE_RIGHT_WORD;
    slop_re_new_mark(&w->mark, w->seen, re->count);
    w->reached_len = 0;
    for (uint32_t i = 0; i < state.len; ++i)
        if (!slop_re_close(re, w, w->pool[state.at + i], context)) return 0;
    bool accepts = false;
    uint32_t n = 0;
    slop_re_new_mark(&w->step_mark, w->step_seen, re->count);
    for (size_t i = 0; i < w->reached_len; ++i) {
        uint32_t pc = w->reached[i];
        if (re->code[pc].op == RE_MATCH) accepts = true;
        else if (!end && slop_re_has(&re->sets[re->code[pc].x], c)) {
            w->step_seen[pc + 1] = w->step_mark;
            w->list[n++] = pc + 1;
        }
    }
    if (state.open && !end && w->step_seen[0] != w->step_mark) w->list[n++] = 0;
    if (n > 1) qsort(w->list, n, sizeof *w->list, slop_re_order);
    if (w->state_count >= RE_DFA_STATES || (w->pool_len && w->pool_len + n > RE_DFA_POOL)) {
        // Start over. The caller's state is gone, but not needed any more.
        slop_re_reset(w);
        ++w->resets;
        *from = 0;
    }
    uint32_t next = slop_re_state(re, w, n, slop_re_word(c) && !end ? re->context & RE_LEFT_WORD : 0, state.open);
    if (!next) return 0;
    uint32_t edge = next << 1 | accepts;
    if (*from) w->edges[(*from - 1) * (size_t)(re->class_count + 2) + column] = edge;
    return edge;
}

typedef struct {
    const SlopRegex *re;
    SlopReWork *w;
    const uint8_t *text;
    size_t len;
    int flags;
} SlopReSearch;

static uint32_t slop_re_left(const SlopReSearch *s, size_t at) {
    uint32_t context = at ? 0 : RE_BEGIN | (s->flags & SLOP_RE_NOTBOL ? 0 : RE_BOL);
    if (at && slop_re_word(s->text[at - 1])) context |= RE_LEFT_WORD;
    return context;
}

static uint32_t slop_re_context(const SlopReSearch *s, size_t at) {
    uint32_t context = slop_re_left(s, at);
    if (at == s->len) context |= RE_END | (s->flags & SLOP_RE_NOTEOL ? 0 : RE_EOL);
    else if (slop_re_word(s->text[at])) context |= RE_RIGHT_WORD;
    return context;
}

// An open scan looks for any match and stops at the first end. It reports
// the last position with nothing under way, so no match starts before that.
// Otherwise find the longest match that starts exactly here.
static int slop_re_scan(const SlopReSearch *s, size_t from, size_t stop, bool open, size_t *end, size_t *idle) {
    const SlopRegex *re = s->re;
    SlopReWork *w = s->w;
    size_t width = re->class_count + 2;
    w->list[0] = 0;
    unsigned resets = w->resets;
    if (w->state_count >= RE_DFA_STATES) slop_re_reset(w);
    uint32_t state = slop_re_state(re, w, 1, slop_re_left(s, from) & re->context, open);
    if (!state) return RE_LACKS_MEMORY;
    int found = 0;
    for (size_t at = from;; ++at) {
        uint32_t column = at < s->len ? re->classes[s->text[at]] :
                          re->class_count + (s->flags & SLOP_RE_NOTEOL ? 1 : 0);
        if (idle && w->states[state - 1].len == 1) *idle = at;
        uint32_t edge = w->edges[(state - 1) * width + column];
        if (!edge && !(edge = slop_re_edge(re, w, &state, column))) return RE_LACKS_MEMORY;
        if (edge & 1) {
            found = 1;
            if (end) *end = at;
            if (open) return 1;
        }
        state = edge >> 1;
        if (at >= s->len || at >= stop || (!open && !w->states[state - 1].len)) return found;
        // Building states faster than reading bytes gains nothing.
        if (w->resets - resets > 4 && at - from < (w->resets - resets) * (size_t)(4 * RE_DFA_STATES))
            return RE_GAVE_UP;
    }
}

static SlopReThread *slop_re_threads(SlopReThread **threads, size_t n) {
    if (!*threads) *threads = malloc(n * sizeof **threads);
    return *threads;
}

// Follow all matches at once, in order of their starts. The first thread to
// reach an instruction has the leftmost start, and no later one can win.
static int slop_re_follow(const SlopReSearch *s, size_t from, size_t *start, size_t *end) {
    const SlopRegex *re = s->re;
    SlopReWork *w = s->w;
    if (!slop_re_threads(&w->now, (size_t)re->count + 1) || !slop_re_threads(&w->next, (size_t)re->count + 1))
        return RE_LACKS_MEMORY;
    size_t count = 0;
    bool found = false;
    for (size_t at = from; at <= s->len; ++at) {
        if (!found && (!re->anchored || !at)) w->now[count++] = (SlopReThread){0, at};
        if (!count && (found || re->anchored)) break;
        uint32_t context = slop_re_context(s, at);
        slop_re_new_mark(&w->mark, w->seen, re->count);
        slop_re_new_mark(&w->step_mark, w->step_seen, re->count);
        size_t kept = 0;
        for (size_t i = 0; i < count && !(found && w->now[i].start > *start); ++i) {
            w->reached_len = 0;
            if (!slop_re_close(re, w, w->now[i].pc, context)) return RE_LACKS_MEMORY;
            for (size_t j = 0; j < w->reached_len; ++j) {
                uint32_t pc = w->reached[j];
                if (re->code[pc].op == RE_MATCH) {
                    found = true;
                    *start = w->now[i].start;
                    *end = at;
                } else if (at < s->len && slop_re_has(&re->sets[re->code[pc].x], s->text[at]))
                    w->next[kept++] = (SlopReThread){pc + 1, w->now[i].start};
            }
        }
        SlopReThread *swap = w->now;
        w->now = w->next;
        w->next = swap;
        count = kept;
    }
    return found;
}

// Registers hold the groups and, after them, a copy from when a group last
// matched some text. An optional group that then matches nothing brings that
// copy back, so (a*)* on "aa" reports "aa". Each change can be undone.
static bool slop_re_set(SlopReWork *w, size_t *depth, size_t *regs, uint32_t slot, size_t value) {
    if (regs[slot] == value) return true;
    if (!slop_re_push(w, depth, (SlopReStep){0, slot, regs[slot]})) return false;
    regs[slot] = value;
    return true;
}

static bool slop_re_save(SlopReWork *w, size_t *depth, size_t *regs, uint32_t slots, const SlopReInst *in, size_t at) {
    if (in->x >= slots) return true;
    if (!(in->x & 1)) return slop_re_set(w, depth, regs, in->x + 1, SIZE_MAX) &&
                             slop_re_set(w, depth, regs, in->x, at);
    bool text = regs[in->x - 1] < at, undo = !text && in->y && regs[slots + in->x - 1] != SIZE_MAX;
    if (!undo && !slop_re_set(w, depth, regs, in->x, at)) return false;
    for (uint32_t i = 0; i < slots && (text || undo); ++i)
        if (!(text ? slop_re_set(w, depth, regs, slots + i, regs[i]) :
                     slop_re_set(w, depth, regs, i, regs[slots + i]))) return false;
    return true;
}

// Given the match, find its groups. Among all ways to match exactly these
// bytes, take the first in order of preference, as glibc does.
static int slop_re_groups(const SlopReSearch *s, size_t start, size_t end, SlopReMatch *out, size_t count) {
    const SlopRegex *re = s->re;
    SlopReWork *w = s->w;
    size_t slots = 4 * count, n = re->count;
    if (n + 1 > SIZE_MAX / 4 / sizeof(size_t) / slots) return SLOP_RE_ESPACE;
    // Threads rarely fill this, and untouched pages cost nothing.
    size_t *now = malloc((n + 1) * slots * sizeof *now), *next = malloc((n + 1) * slots * sizeof *next);
    uint32_t *pcs = malloc((n + 1) * sizeof *pcs), *later = malloc((n + 1) * sizeof *later);
    size_t *caps = malloc(slots * sizeof *caps);
    int result = SLOP_RE_ESPACE;
    if (!now || !next || !pcs || !later || !caps) goto done;
    for (size_t i = 0; i < slots; ++i) now[i] = SIZE_MAX;
    pcs[0] = 0;
    size_t live = 1;
    for (size_t at = start;; ++at) {
        uint32_t context = slop_re_context(s, at);
        slop_re_new_mark(&w->mark, w->seen, n);
        size_t kept = 0;
        for (size_t i = 0; i < live; ++i) {
            memcpy(caps, now + i * slots, slots * sizeof *caps);
            size_t depth = 0;
            uint32_t pc = pcs[i];
            for (;;) {
                bool follow = w->seen[pc] != w->mark;
                if (follow) {
                    w->seen[pc] = w->mark;
                    const SlopReInst *in = re->code + pc;
                    if (in->op == RE_SPLIT) {
                        if (!slop_re_push(w, &depth, (SlopReStep){.pc = in->y, .slot = UINT32_MAX})) goto done;
                        pc = in->x;
                    } else if (in->op == RE_LOOP) {
                        pc = w->seen[in->x] == w->mark ? re->code[in->x].y : in->x;
                    } else if (in->op == RE_SAVE) {
                        if (!slop_re_save(w, &depth, caps, (uint32_t)slots / 2, in, at)) goto done;
                        ++pc;
                    } else if (in->op == RE_AT) {
                        follow = slop_re_holds(in->x, context);
                        ++pc;
                    } else {
                        follow = false;
                        if (in->op == RE_MATCH && at == end) {
                            for (size_t k = 1; k < count; ++k) {
                                bool set = caps[2*k] != SIZE_MAX && caps[2*k+1] != SIZE_MAX;
                                out[k] = set ? (SlopReMatch){(ptrdiff_t)caps[2*k], (ptrdiff_t)caps[2*k+1]} :
                                               (SlopReMatch){-1, -1};
                            }
                            result = SLOP_RE_OK;
                            goto done;
                        }
                        if (in->op == RE_SET && at < end && slop_re_has(&re->sets[in->x], s->text[at])) {
                            later[kept] = pc + 1;
                            memcpy(next + kept++ * slots, caps, slots * sizeof *caps);
                        }
                    }
                }
                if (follow) continue;
                while (depth && w->stack[depth - 1].slot != UINT32_MAX) {
                    --depth;
                    caps[w->stack[depth].slot] = w->stack[depth].old;
                }
                if (!depth) break;
                pc = w->stack[--depth].pc;
            }
        }
        if (at == end || !kept) break;
        size_t *swap = now;
        now = next;
        next = swap;
        uint32_t *swap_pcs = pcs;
        pcs = later;
        later = swap_pcs;
        live = kept;
    }
done:
    free(now);
    free(next);
    free(pcs);
    free(later);
    free(caps);
    return result;
}

// With back references, what follows depends on the text of the groups too.
// Try every path once for each instruction, position and referenced text.
enum { RE_VISITS = 1 << 26, RE_STEPS = 1 << 28 };
typedef struct { uint32_t round, entry; } SlopReVisit;
typedef struct {
    SlopReVisit *table;
    size_t *keys, width, count, cap, mask;
    uint32_t round;
} SlopReSeen;

// 1 if the key is new, 0 if it is known and -1 without memory.
static int slop_re_visit(SlopReSeen *v, const size_t *key) {
    if (!v->table || v->count * 2 > v->mask) {
        size_t size = v->table ? 2 * (v->mask + 1) : 256;
        if (v->count * v->width > RE_VISITS) return -1;
        SlopReVisit *table = calloc(size, sizeof *table);
        if (!table) return -1;
        for (size_t i = 0; i < v->count; ++i) {
            uint64_t hash = 0;
            for (size_t j = 0; j < v->width; ++j) hash = (hash ^ v->keys[i * v->width + j]) * UINT64_C(0x9E3779B97F4A7C15);
            size_t slot = (size_t)(hash >> 20) & (size - 1);
            while (table[slot].round) slot = (slot + 1) & (size - 1);
            table[slot] = (SlopReVisit){1, (uint32_t)i};
        }
        free(v->table);
        v->table = table;
        v->mask = size - 1;
        v->round = 1;
    }
    uint64_t hash = 0;
    for (size_t j = 0; j < v->width; ++j) hash = (hash ^ key[j]) * UINT64_C(0x9E3779B97F4A7C15);
    size_t slot = (size_t)(hash >> 20) & v->mask;
    for (; v->table[slot].round == v->round; slot = (slot + 1) & v->mask)
        if (!memcmp(v->keys + v->table[slot].entry * v->width, key, v->width * sizeof *key)) return 0;
    if (v->count == v->cap) {
        size_t cap = v->cap ? v->cap * 2 : 128;
        size_t *keys = realloc(v->keys, cap * v->width * sizeof *keys);
        if (!keys) return -1;
        v->keys = keys;
        v->cap = cap;
    }
    memcpy(v->keys + v->count * v->width, key, v->width * sizeof *key);
    v->table[slot] = (SlopReVisit){v->round, (uint32_t)v->count++};
    return 1;
}

static int slop_re_search(const SlopReSearch *s, size_t from, SlopReMatch *out, size_t count) {
    const SlopRegex *re = s->re;
    SlopReWork *w = s->w;
    size_t slots = 2 * ((size_t)re->groups + 1), steps = 0, best = 0;
    size_t *caps = malloc(3 * slots * sizeof *caps);
    if (!caps) return SLOP_RE_ESPACE;
    size_t *won = caps + 2 * slots, key[2 + 18];
    SlopReSeen seen = {.width = 2, .round = 1};
    for (int g = 1; g < 10; ++g) if (re->refs >> g & 1) seen.width += 2;
    int result = SLOP_RE_NOMATCH;
    for (size_t start = from; start <= s->len && result == SLOP_RE_NOMATCH; ++start) {
        if (re->anchored && start) break;
        if (!re->nullable && (start == s->len || !re->first[s->text[start]])) continue;
        for (size_t i = 0; i < 2 * slots; ++i) caps[i] = SIZE_MAX;
        if (seen.count) {
            seen.count = 0;
            if (!++seen.round) {
                memset(seen.table, 0, (seen.mask + 1) * sizeof *seen.table);
                seen.round = 1;
            }
        }
        uint32_t pc = 0;
        size_t at = start, depth = 0;
        for (;;) {
            if (++steps > RE_STEPS) { result = SLOP_RE_ESPACE; break; }
            const SlopReInst *in = re->code + pc;
            bool follow = true;
            if (in->op == RE_SPLIT || in->op == RE_LOOP) {
                size_t n = 2;
                bool back = in->op == RE_LOOP;
                key[0] = back ? in->x : pc;
                key[1] = at;
                for (size_t g = 1; g < 10; ++g)
                    if (re->refs >> g & 1) { key[n++] = caps[2*g]; key[n++] = caps[2*g+1]; }
                int fresh = slop_re_visit(&seen, key);
                if (fresh < 0) { result = SLOP_RE_ESPACE; break; }
                const SlopReInst *split = re->code + key[0];
                if (fresh) {
                    if (!slop_re_push(w, &depth, (SlopReStep){split->y, UINT32_MAX, at})) { result = SLOP_RE_ESPACE; break; }
                    pc = split->x;
                } else if (back) pc = split->y;
                else follow = false;
            } else if (in->op == RE_SAVE) {
                if (!slop_re_save(w, &depth, caps, (uint32_t)slots, in, at)) { result = SLOP_RE_ESPACE; break; }
                ++pc;
            } else if (in->op == RE_AT) {
                follow = slop_re_holds(in->x, slop_re_context(s, at));
                ++pc;
            } else if (in->op == RE_SET) {
                follow = at < s->len && slop_re_has(&re->sets[in->x], s->text[at]);
                ++pc;
                ++at;
            } else if (in->op == RE_REF) {
                size_t lo = caps[2 * in->x], hi = caps[2 * in->x + 1];
                follow = lo != SIZE_MAX && hi != SIZE_MAX && lo <= hi && hi - lo <= s->len - at;
                for (size_t i = lo; follow && i < hi; ++i, ++at) {
                    uint8_t a = s->text[i], b = s->text[at];
                    follow = re->fold ? slop_re_fold(a) == slop_re_fold(b) : a == b;
                }
                ++pc;
            } else {
                if (result != SLOP_RE_OK || at > best) {
                    memcpy(won, caps, slots * sizeof *won);
                    best = at;
                }
                result = SLOP_RE_OK;
                if (at == s->len) break;
                follow = false;
            }
            if (follow) continue;
            while (depth && w->stack[depth - 1].slot != UINT32_MAX) {
                --depth;
                caps[w->stack[depth].slot] = w->stack[depth].old;
            }
            if (!depth) break;
            pc = w->stack[--depth].pc;
            at = w->stack[depth].old;
        }
        if (result != SLOP_RE_OK) continue;
        out[0] = (SlopReMatch){(ptrdiff_t)start, (ptrdiff_t)best};
        for (size_t g = 1; g < count; ++g) {
            bool set = won[2*g] != SIZE_MAX && won[2*g+1] != SIZE_MAX;
            out[g] = set ? (SlopReMatch){(ptrdiff_t)won[2*g], (ptrdiff_t)won[2*g+1]} : (SlopReMatch){-1, -1};
        }
    }
    free(caps);
    free(seen.table);
    free(seen.keys);
    return result;
}

static int slop_re_locate(const SlopReSearch *s, size_t from, size_t *start, size_t *end) {
    const SlopRegex *re = s->re;
    if (re->anchored) {
        if (from) return 0;
        *start = 0;
        int found = slop_re_scan(s, 0, SIZE_MAX, false, end, NULL);
        return found == RE_GAVE_UP ? slop_re_follow(s, 0, start, end) : found;
    }
    size_t first, begin = from;
    int found = slop_re_scan(s, from, SIZE_MAX, true, &first, NULL);
    if (found == 1) found = slop_re_scan(s, from, first, true, NULL, &begin);
    if (found == RE_GAVE_UP) return slop_re_follow(s, from, start, end);
    if (found <= 0) return found;
    // The leftmost match usually starts at one of the next few bytes.
    for (size_t at = begin; at <= first && at - begin < 8; ++at) {
        if (!re->nullable && (at == s->len || !re->first[s->text[at]])) continue;
        *start = at;
        found = slop_re_scan(s, at, SIZE_MAX, false, end, NULL);
        if (found == RE_GAVE_UP) break;
        if (found) return found;
    }
    return slop_re_follow(s, begin, start, end);
}

// Offsets are relative to text. The bytes before from still count as context.
static int slop_re_exec(const SlopRegexT *regex, const char *text, size_t from, size_t len, size_t count,
                        SlopReMatch *out, int flags) {
    SlopRegex *re = regex->impl;
    _Atomic(SlopReWork *) *slot = slop_re_slot(re);
    SlopReWork *w = atomic_exchange(slot, NULL);
    if (!w && !(w = slop_re_new_work(re))) return SLOP_RE_ESPACE;
    SlopReSearch s = {re, w, (const uint8_t *)text, len, flags};
    size_t start = 0, end = 0, wanted = count < re->groups + (size_t)1 ? count : re->groups + (size_t)1;
    SlopReMatch whole[1];
    int result;
    if (re->refs) result = slop_re_search(&s, from, count ? out : whole, count ? wanted : 1);
    else {
        int found = slop_re_locate(&s, from, &start, &end);
        result = found == 1 ? SLOP_RE_OK : found ? SLOP_RE_ESPACE : SLOP_RE_NOMATCH;
        if (!result && wanted > 1) result = slop_re_groups(&s, start, end, out, wanted);
        if (!result && count) out[0] = (SlopReMatch){(ptrdiff_t)start, (ptrdiff_t)end};
    }
    if (!result) for (size_t i = wanted; i < count; ++i) out[i] = (SlopReMatch){-1, -1};
    slop_re_free_work(atomic_exchange(slot, w));
    return result;
}

static void slop_re_free(SlopRegexT *regex) {
    SlopRegex *re = regex->impl;
    regex->impl = NULL;
    if (!re) return;
    for (size_t i = 0; i < SLOP_RE_SLOTS; ++i) slop_re_free_work(atomic_load(&re->work[i]));
    free(re->code);
    free(re->sets);
    free(re);
}

static int slop_re_compile(SlopRegexT *regex, const char *source, int flags) {
    SlopRegex *re = calloc(1, sizeof *re);
    *regex = (SlopRegexT){0, re};
    if (!re) return SLOP_RE_ESPACE;
    re->fold = (flags & SLOP_RE_ICASE) != 0;
    SlopReParse p = {.s = (const uint8_t *)source, .n = strlen(source), .re = re};
    slop_re_node(&p, RE_EMPTY, 0, 0);
    uint32_t root = p.error ? 0 : slop_re_choice(&p);
    if (!p.error) slop_re_emit(&p, root, false, false);
    if (!p.error) slop_re_put(&p, RE_MATCH, 0, 0);
    free(p.nodes);
    if (p.error) {
        slop_re_free(regex);
        return p.error;
    }
    regex->re_nsub = re->groups;
    re->class_count = 1;
    for (uint32_t i = 0; i < re->set_count; ++i) slop_re_split_classes(re, re->sets + i);
    for (uint32_t i = 0; i < re->count; ++i) {
        if (re->code[i].op != RE_AT) continue;
        if (re->code[i].x == AT_BOL) re->context |= RE_BOL;
        if (re->code[i].x == AT_BEGIN) re->context |= RE_BEGIN;
        if (re->code[i].x < AT_WORD_START) continue;
        if (!(re->context & RE_LEFT_WORD)) {
            SlopReSet word = {{0}};
            for (int c = 0; c < 256; ++c) if (slop_re_word((uint8_t)c)) slop_re_add(&word, (uint8_t)c);
            slop_re_split_classes(re, &word);
        }
        re->context |= RE_LEFT_WORD;
    }
    for (int c = 256; c--;) re->sample[re->classes[c]] = (uint8_t)c;
    uint32_t pc = 0;
    while (re->code[pc].op == RE_SAVE) ++pc;
    re->anchored = re->code[pc].op == RE_AT && (re->code[pc].x == AT_BOL || re->code[pc].x == AT_BEGIN);
    // Follow every assertion to find which bytes can start a match.
    SlopReWork *w = slop_re_new_work(re);
    uint32_t *todo = malloc((2 * (size_t)re->count + 1) * sizeof *todo);
    if (!w || !todo) {
        slop_re_free_work(w);
        free(todo);
        slop_re_free(regex);
        return SLOP_RE_ESPACE;
    }
    size_t n = 1;
    todo[0] = 0;
    while (n) {
        pc = todo[--n];
        if (w->seen[pc]) continue;
        w->seen[pc] = 1;
        const SlopReInst *in = re->code + pc;
        if (in->op == RE_MATCH || in->op == RE_REF) re->nullable = true;
        else if (in->op == RE_SET) {
            for (int c = 0; c < 256; ++c) re->first[c] |= slop_re_has(&re->sets[in->x], (uint8_t)c);
        } else if (in->op == RE_SPLIT) {
            todo[n++] = in->y;
            todo[n++] = in->x;
        } else todo[n++] = in->op == RE_LOOP ? in->x : pc + 1;
    }
    free(todo);
    w->mark = 1;
    atomic_store(slop_re_slot(re), w);
    return SLOP_RE_OK;
}

static const char *slop_re_message(int code) {
    static const char *const text[] = {
        "Success", "No match", "Invalid regular expression", "Invalid collation character",
        "Invalid character class name", "Trailing backslash", "Invalid back reference",
        "Unmatched [, [^, [:, [., or [=", "Unmatched ( or \\(", "Unmatched \\{", "Invalid content of \\{\\}",
        "Invalid range end", "Memory exhausted", "Invalid preceding regular expression",
        "Premature end of regular expression", "Regular expression too big"
    };
    return code >= 0 && (size_t)code < sizeof text / sizeof *text ? text[code] : "Invalid regular expression";
}

// Test one bracket expression of a glob and step past it. Without a closing
// bracket, the opening one stands for itself, except after an open range.
enum { SLOP_GLOB_PATH = 1, SLOP_GLOB_FOLD = 2 };
static const uint8_t *slop_glob_bracket(const uint8_t *p, uint8_t c, int flags, bool *matched) {
    const uint8_t *s = p + 1;
    bool fold = (flags & SLOP_GLOB_FOLD) != 0, invert = *s == '!' || *s == '^', hit = false;
    if (invert) ++s;
    if (fold) c = slop_re_fold(c);
    for (bool first = true; first || *s != ']'; first = false) {
        uint8_t low = *s;
        if (!low) return NULL;
        if (low == '[' && s[1] == ':') {
            const char *end = strstr((const char *)s + 2, ":]");
            SlopReSet set = {{0}};
            if (end && slop_re_class((const char *)s + 2, (size_t)(end - (const char *)s) - 2, &set)) {
                hit |= slop_re_has(&set, c) || (fold && c >= 'a' && c <= 'z' && slop_re_has(&set, (uint8_t)(c - 32)));
                s = (const uint8_t *)end + 2;
                continue;
            }
        }
        if (low == '[' && (s[1] == '.' || s[1] == '=') && s[2] && s[3] == s[1] && s[4] == ']') {
            low = s[2];
            s += 5;
        } else {
            if (low == '\\' && !(low = *++s)) return NULL;
            ++s;
        }
        uint8_t high = low;
        if (*s == '-' && s[1] != ']') {
            if (!s[1]) return s + 1; // Nothing can match here or later.
            high = *++s;
            if (high == '[' && (s[1] == '.' || s[1] == '=') && s[2] && s[3] == s[1] && s[4] == ']') {
                high = s[2];
                s += 5;
            } else {
                if (high == '\\' && !(high = *++s)) return NULL;
                ++s;
            }
        }
        hit |= fold ? slop_re_fold(low) <= c && c <= slop_re_fold(high) : low <= c && c <= high;
    }
    *matched = hit != invert;
    return s + 1;
}

// Only the last star can need another try. With SLOP_GLOB_PATH no wildcard
// crosses a slash, which also separates the stars on either side of it.
static bool slop_glob(const char *pattern, const char *text, int flags) {
    const uint8_t *p = (const uint8_t *)pattern, *s = (const uint8_t *)text, *star = NULL, *retry = NULL;
    bool path = (flags & SLOP_GLOB_PATH) != 0, fold = (flags & SLOP_GLOB_FOLD) != 0;
    for (;;) {
        bool matched = false;
        const uint8_t *next = p + 1;
        if (*p == '*') {
            star = p++;
            retry = s;
            continue;
        }
        if (!*p && !*s) return true;
        if (*p && *s) {
            uint8_t want = *p;
            bool slash = *s == '/' && path;
            if (want == '?') matched = !slash;
            else if (want == '[' && (next = slop_glob_bracket(p, *s, flags, &matched))) matched = matched && !slash;
            else {
                next = p + 1;
                if (want == '\\') want = *next++;
                if (!want) return false;
                matched = fold ? slop_re_fold(want) == slop_re_fold(*s) : want == *s;
            }
        }
        if (matched) {
            p = next;
            ++s;
            continue;
        }
        if (!star || !*retry || (path && *retry == '/')) return false;
        p = star + 1;
        s = ++retry;
    }
}

#ifdef _WIN32
// The names that byte_search.h and path_ignore.h expect from the C library.
typedef SlopRegexT regex_t;
typedef SlopReMatch regmatch_t;
typedef ptrdiff_t regoff_t;
enum { REG_EXTENDED = 1, REG_ICASE = SLOP_RE_ICASE };
enum { REG_NOTBOL = SLOP_RE_NOTBOL, REG_NOTEOL = SLOP_RE_NOTEOL };
enum { REG_NOMATCH = SLOP_RE_NOMATCH, REG_ESPACE = SLOP_RE_ESPACE };
#define REG_STARTEND 4
enum { FNM_NOMATCH = 1, FNM_PATHNAME = SLOP_GLOB_PATH };
#define FNM_CASEFOLD SLOP_GLOB_FOLD

static inline int regcomp(regex_t *re, const char *source, int flags) {
    return slop_re_compile(re, source, flags & REG_ICASE);
}
static inline int regexec(const regex_t *re, const char *text, size_t count, regmatch_t *out, int flags) {
    return slop_re_exec(re, text, (size_t)out[0].rm_so, (size_t)out[0].rm_eo, count, out,
                        flags & (REG_NOTBOL | REG_NOTEOL));
}
static inline size_t regerror(int code, const regex_t *re, char *out, size_t size) {
    (void)re;
    const char *text = slop_re_message(code);
    size_t n = strlen(text);
    if (size) {
        size_t kept = n < size ? n : size - 1;
        memcpy(out, text, kept);
        out[kept] = 0;
    }
    return n + 1;
}
static inline void regfree(regex_t *re) { slop_re_free(re); }
static inline int fnmatch(const char *pattern, const char *text, int flags) {
    return slop_glob(pattern, text, flags) ? 0 : FNM_NOMATCH;
}
#endif
#endif
