#ifndef SLOP_SAVED_STATE_H
#define SLOP_SAVED_STATE_H

// Keep a program's word heap in a file, so that the next run with the same
// question can answer it again or go on from there. system.h includes this
// file only for a build that defines SLOP_SAVED_STATE as the name of an
// environment variable. Nothing here happens until a person sets that variable
// to a folder.
//
// A state has three files. The base is the heap and its texts after a full
// run and never changes. The delta holds the pages that later runs changed. The
// seal names both and lists everything the answer depends on. A new seal
// replaces the old one in a single step, so a reader sees the old state or the
// new one. Whatever looks wrong leads to an ordinary run.
#if !defined(SLOP_HEAP_BASE) || !defined(SLOP_KEY_BASE)
#error "a saved state needs SLOP_HEAP_WORDS, SLOP_NUMBERED_KEYS and SLOP_KEY_BASE on 64-bit Linux"
#endif
#include <dirent.h>
#include <signal.h>
#include <sys/file.h>
#include "staging.h"
#include <sys/vfs.h>

// Other variables that the program reads, each ending in a zero byte.
#ifndef SLOP_STATE_ENV
#define SLOP_STATE_ENV "PWD\0"
#endif
#define SLOP_STATE_SKIP "SLOP_STATE_SKIP"
// Linux writes a new random number here each time it starts.
#ifndef SLOP_STATE_BOOT
#define SLOP_STATE_BOOT "/proc/sys/kernel/random/boot_id"
#endif
enum { SLOP_PAGE = 4096, SLOP_CHUNK = 1 << 20, SLOP_STATE_TOUCHED = 64, SLOP_STATE_KEPT = 64 };
#define SLOP_STATE_MOST (UINT64_C(8) << 30) // bytes for all states in the folder
#define SLOP_STATE_LEFT UINT64_C(3600000000000) // An hour after its last write, nobody will finish a file.
#define SLOP_STATE_RACY UINT64_C(2000000000)

typedef struct { uint64_t dev, ino, size, mtime, ctime; } SlopFileId;
typedef struct { uint64_t a, b; } SlopSum;

// A record is a question that the program asked the disk, with the answer.
//   f F  a file is there, or not      d D  a directory is there, or not
//   s c  the bytes of a source file, or of any other file
//   l g  the names in a directory, or in one that a glob looked through
//   r    the real path
// The path follows and ends in a zero byte. So does a real path after it.
typedef struct {
    uint32_t size;
    uint16_t path;
    uint8_t kind, racy;
    SlopFileId id;
    SlopSum sum;
} SlopRecord;

// Lengths in bytes of what a base holds, each part starting on a page.
typedef struct {
    uint64_t low;        // globals, from the start of the heap
    uint64_t from, to;   // everything after the frames
    uint64_t keys;       // texts
    uint64_t names, cap; // entries and slots of the table of texts
} SlopImage;

typedef struct {
    uint64_t name;       // a random number that is part of the file's name
    SlopFileId id;
    SlopSum sum;
} SlopStateFile;

typedef struct {
    char magic[8];
    SlopSum sum;         // of everything after it
    uint64_t size;
    SlopSum key;
    char boot[40];
    SlopStateFile base, delta;
    SlopImage image, now;
    uint64_t whole;      // the size of the heap after the last ordinary run
    uint64_t records, output, code;
} SlopSeal;
#define SLOP_STATE_MAGIC "slopst02"

static struct {
    bool on, resumed, answered;
    int dir;
    char key[33];
    char boot[40];
    SlopSum sum;
    SlopSeal *seal;      // the one this run started from
    int code;            // the exit status once answered
    size_t touched;      // files that only looked changed
    uint8_t *changes;    // what a resumed program has to look at
    size_t changes_len, changes_cap;
} slop_state = {.dir = -1};

static inline uint64_t slop_state_mix(uint64_t a, uint64_t b) {
    unsigned __int128 p = (unsigned __int128)a * b;
    return (uint64_t)p ^ (uint64_t)(p >> 64);
}

// Notices accidents. It is no defence against someone who can write the files.
static SlopSum slop_state_sum(SlopSum s, const void *data, size_t n) {
    const uint8_t *p = data;
    uint64_t a = s.a ^ UINT64_C(0xa0761d6478bd642f) ^ n, b = s.b ^ UINT64_C(0xe7037ed1a0b428db);
    uint64_t w[4];
    for (; n >= sizeof w; n -= sizeof w, p += sizeof w) {
        memcpy(w, p, sizeof w);
        a = slop_state_mix(w[0] ^ a, w[1] ^ UINT64_C(0x8ebc6af09c88c6e3)) + (a << 7 | a >> 57);
        b = slop_state_mix(w[2] ^ b, w[3] ^ UINT64_C(0x589965cc75374cc3)) + (b << 7 | b >> 57);
    }
    if (n) {
        memset(w, 0, sizeof w);
        memcpy(w, p, n);
        a = slop_state_mix(w[0] ^ a, w[1] ^ UINT64_C(0x8ebc6af09c88c6e3)) + (a << 7 | a >> 57);
        b = slop_state_mix(w[2] ^ b, w[3] ^ UINT64_C(0x589965cc75374cc3)) + (b << 7 | b >> 57);
    }
    s.a = slop_state_mix(a ^ (b << 32 | b >> 32), UINT64_C(0x1d8e4e27c47d124f));
    s.b = slop_state_mix(b ^ s.a, UINT64_C(0xeb44accab455d165)) ^ a;
    return s;
}
static inline bool slop_same_sum(SlopSum x, SlopSum y) { return x.a == y.a && x.b == y.b; }
static inline bool slop_same_id(const SlopFileId *x, const SlopFileId *y) { return !memcmp(x, y, sizeof *x); }

static uint64_t slop_state_time(struct timespec t) { return (uint64_t)t.tv_sec * 1000000000u + (uint64_t)t.tv_nsec; }
static SlopFileId slop_state_id(const struct stat *st) {
    return (SlopFileId){(uint64_t)st->st_dev, (uint64_t)st->st_ino, (uint64_t)st->st_size,
                        slop_state_time(st->st_mtim), slop_state_time(st->st_ctim)};
}

typedef struct { uint8_t *data; size_t len, cap; } SlopGrow;
static void *slop_state_room(SlopGrow *g, size_t n) {
    if (n > g->cap - g->len) g->data = slop_grow_array(g->data, &g->cap, add(g->len, n), 1);
    void *p = g->data + g->len;
    g->len += n;
    return p;
}

static bool slop_state_read(int fd, void *to, size_t n, uint64_t at) {
    for (uint8_t *p = to; n;) {
        ssize_t k = pread(fd, p, n < ((size_t)1 << 30) ? n : (size_t)1 << 30, (off_t)at);
        if (k < 0 && errno == EINTR) continue;
        if (k <= 0) return false;
        p += k; at += (uint64_t)k; n -= (size_t)k;
    }
    return true;
}
static bool slop_state_write(int fd, const void *from, size_t n, uint64_t at) {
    for (const uint8_t *p = from; n;) {
        ssize_t k = pwrite(fd, p, n < ((size_t)1 << 30) ? n : (size_t)1 << 30, (off_t)at);
        if (k < 0 && errno == EINTR) continue;
        if (k <= 0) return false;
        p += k; at += (uint64_t)k; n -= (size_t)k;
    }
    return true;
}

// The bytes of an ordinary file, and its identity from before reading them.
static bool slop_state_file(const char *path, SlopFileId *id, SlopSum *sum) {
    static uint8_t *room;
    static size_t cap;
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NONBLOCK);
    if (fd < 0) return false;
    struct stat st;
    bool ok = !fstat(fd, &st) && S_ISREG(st.st_mode);
    size_t size = ok ? (size_t)st.st_size : 0;
    if (ok && size >= cap) {
        free(room);
        cap = size * 2 + 65536;
        room = malloc(cap);
        if (!room) { cap = 0; ok = false; }
    }
    if (ok) ok = slop_state_read(fd, room, size, 0);
    if (ok) {
        *id = slop_state_id(&st);
        *sum = slop_state_sum((SlopSum){0}, room, size);
    }
    close(fd);
    return ok;
}

// The names in a directory and what each one is, in any order. A directory that
// can't be read has no names, as in the program.
static SlopSum slop_state_name(SlopSum total, uint8_t kind, const char *name, size_t n) {
    SlopSum one = slop_state_sum((SlopSum){kind, 0}, name, n);
    return (SlopSum){total.a + one.a, total.b + one.b};
}
static SlopSum slop_state_list(const char *path) {
    SlopSum total = {0};
    DIR *dir = opendir(path);
    if (!dir) return total;
    total.a = 1;
    for (struct dirent *e; (e = readdir(dir));) {
        const char *n = e->d_name;
        if (n[0] == '.' && (!n[1] || (n[1] == '.' && !n[2]))) continue;
        uint8_t kind = e->d_type == DT_REG ? '1' : e->d_type == DT_DIR ? '2' : e->d_type == DT_LNK ? '3' : 0;
        struct stat st;
        if (e->d_type == DT_UNKNOWN && !fstatat(dirfd(dir), n, &st, AT_SYMLINK_NOFOLLOW))
            kind = S_ISREG(st.st_mode) ? '1' : S_ISDIR(st.st_mode) ? '2' : S_ISLNK(st.st_mode) ? '3' : 0;
        total = slop_state_name(total, kind, n, strlen(n));
    }
    closedir(dir);
    return total;
}

static bool slop_state_real(const char *path, char *out, size_t cap) {
    int fd = open(path, O_PATH | O_CLOEXEC);
    if (fd < 0) return false;
    char link[40];
    snprintf(link, sizeof link, "/proc/self/fd/%d", fd);
    ssize_t n = readlink(link, out, cap);
    close(fd);
    if (n < 0 || (size_t)n >= cap) return false;
    out[n] = 0;
    return true;
}

static uint64_t slop_state_now(void) {
    struct timespec t;
    return clock_gettime(CLOCK_REALTIME, &t) ? 0 : slop_state_time(t);
}
// A file that changed so recently could change again without a new time.
static bool slop_state_fresh(const SlopFileId *id, uint64_t now) {
    return id->ctime + SLOP_STATE_RACY > now || id->mtime + SLOP_STATE_RACY > now;
}

static inline const char *slop_record_path(const SlopRecord *r) { return (const char *)(r + 1); }

// Ask one question again: 0 for the same answer, 1 for a source file with other
// text, 2 for a directory with other names under a glob, 3 for anything else. A
// file with a new time and the same bytes gets its new identity.
static int slop_state_ask(SlopRecord *r, uint64_t now) {
    const char *path = slop_record_path(r);
    struct stat st;
    if (r->kind == 'r') {
        char real[PATH_MAX];
        return slop_state_real(path, real, sizeof real) && !strcmp(real, path + r->path + 1) ? 0 : 3;
    }
    bool there = !stat(path, &st), dir = there && S_ISDIR(st.st_mode);
    switch (r->kind) {
    case 'f': return there && !dir ? 0 : 3;
    case 'F': return there && !dir ? 3 : 0;
    case 'd': return dir ? 0 : 3;
    case 'D': return dir ? 3 : 0;
    }
    SlopFileId id = {0};
    if (there) id = slop_state_id(&st);
    if (slop_same_id(&id, &r->id) && !r->racy) return 0;
    if (r->kind == 'l' || r->kind == 'g') {
        SlopSum sum = slop_state_list(path);
        bool same = slop_same_sum(sum, r->sum);
        if (!same && r->kind == 'l') return 3;
        r->id = id;
        r->sum = sum;
        r->racy = slop_state_fresh(&id, now);
        ++slop_state.touched;
        return same ? 0 : 2;
    }
    SlopSum sum;
    if (!there || !slop_state_file(path, &id, &sum)) return 3;
    if (!slop_same_sum(sum, r->sum)) return r->kind == 's' ? 1 : 3;
    r->id = id;
    r->racy = slop_state_fresh(&id, now);
    ++slop_state.touched;
    return 0;
}

static bool slop_state_boot(char out[40]) {
    memset(out, 0, 40);
    int fd = open(SLOP_STATE_BOOT, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return false;
    ssize_t n = read(fd, out, 36);
    close(fd);
    return n == 36;
}

// What makes two runs the same question: this very program, its arguments, the
// folder it runs in, and the variables that it reads.
static bool slop_state_key(SlopSum *key) {
    struct stat st;
    char cwd[PATH_MAX];
    if (stat("/proc/self/exe", &st) || !getcwd(cwd, sizeof cwd)) return false;
    SlopFileId id = slop_state_id(&st);
    id.dev = 0; // Some file systems get another number after a restart.
    SlopSum s = slop_state_sum((SlopSum){0}, SLOP_STATE_MAGIC, 8);
    s = slop_state_sum(s, &id, sizeof id);
    uint64_t numbers[] = {(uint64_t)geteuid(), (uint64_t)sysconf(_SC_PAGESIZE), (uint64_t)slop_argc, SLOP_HEAP_WORDS};
    s = slop_state_sum(s, numbers, sizeof numbers);
    for (int i = -1; i < slop_argc; ++i) s = slop_state_sum(s, slop_argv[i], strlen(slop_argv[i]));
    s = slop_state_sum(s, cwd, strlen(cwd));
    for (const char *name = SLOP_STATE_ENV; *name; name += strlen(name) + 1) {
        const char *value = getenv(name);
        s = slop_state_sum(s, value ? value : "\1", value ? strlen(value) : 1);
    }
    *key = s;
    return true;
}

static void slop_state_named(char *out, size_t cap, const char *kind, uint64_t number) {
    if (number) snprintf(out, cap, "%s-%016llx.%s", slop_state.key, (unsigned long long)number, kind);
    else snprintf(out, cap, "%s.%s", slop_state.key, kind);
}

// Open a file of this state that only its owner can touch.
static int slop_state_open_file(const char *kind, uint64_t number, struct stat *st) {
    char name[80];
    slop_state_named(name, sizeof name, kind, number);
    int fd = openat(slop_state.dir, name, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) return -1;
    if (fstat(fd, st) || !S_ISREG(st->st_mode) || st->st_uid != geteuid() || (st->st_mode & 077)) {
        close(fd);
        return -1;
    }
    return fd;
}

static SlopSeal *slop_state_read_seal(void) {
    struct stat st;
    int fd = slop_state_open_file("seal", 0, &st);
    if (fd < 0) return NULL;
    size_t size = (size_t)st.st_size;
    SlopSeal *seal = size >= sizeof *seal && size < ((size_t)1 << 32) ? malloc(size) : NULL;
    bool ok = seal && slop_state_read(fd, seal, size, 0);
    close(fd);
    const size_t after = offsetof(SlopSeal, size);
    ok = ok && !memcmp(seal->magic, SLOP_STATE_MAGIC, 8) && seal->size == size
        && slop_same_sum(seal->key, slop_state.sum)
        && slop_same_sum(seal->sum, slop_state_sum((SlopSum){0}, (uint8_t *)seal + after, size - after))
        && seal->records <= size && seal->output <= size && sizeof *seal + seal->records + seal->output == size;
    if (!ok) { free(seal); return NULL; }
    return seal;
}

static void slop_state_note(char kind, const char *path) {
    SlopGrow g = {slop_state.changes, slop_state.changes_len, slop_state.changes_cap};
    size_t n = strlen(path);
    char *p = slop_state_room(&g, n + 2);
    p[0] = kind;
    memcpy(p + 1, path, n + 1);
    slop_state.changes = g.data; slop_state.changes_len = g.len; slop_state.changes_cap = g.cap;
}

// Ask every question again. The result is as for slop_state_ask.
static int slop_state_ask_all(SlopSeal *seal) {
    uint8_t *p = (uint8_t *)(seal + 1), *end = p + seal->records;
    uint64_t now = slop_state_now();
    int worst = 0;
    while (p < end) {
        SlopRecord *r = (SlopRecord *)p;
        int answer = slop_state_ask(r, now);
        if (answer == 3) {
            if (getenv("SLOP_STATE_WHY")) fprintf(stderr, "state: %c %s\n", r->kind, slop_record_path(r));
            return 3;
        }
        if (answer) slop_state_note(answer == 1 ? 's' : 'g', slop_record_path(r));
        if (answer > worst) worst = answer;
        p += r->size;
    }
    return worst;
}

static uint64_t slop_page_up(uint64_t n) { return (n + SLOP_PAGE - 1) & ~(uint64_t)(SLOP_PAGE - 1); }
static uint64_t slop_chunk_up(uint64_t n) { return (n + SLOP_CHUNK - 1) & ~(uint64_t)(SLOP_CHUNK - 1); }

typedef struct { uint8_t *data; uint64_t size, at; } SlopPart;
static uint64_t slop_state_parts(const SlopImage *i, WordMap m, SlopPart out[5]) {
    uint8_t *heap = (uint8_t *)SLOP_HEAP_BASE;
    out[0] = (SlopPart){heap, i->low, 0};
    out[1] = (SlopPart){heap + i->from, i->to - i->from, 0};
    out[2] = (SlopPart){(uint8_t *)SLOP_KEY_BASE, i->keys, 0};
    out[3] = (SlopPart){(uint8_t *)m->entries, i->names * sizeof(SlMapEntry), 0};
    out[4] = (SlopPart){(uint8_t *)m->slots, i->cap * sizeof(size_t), 0};
    uint64_t at = 0;
    for (int k = 0; k < 5; ++k) {
        out[k].at = at;
        at += slop_chunk_up(out[k].size);
    }
    return at;
}

// Within one boot, a file with the same identity has the same bytes. After a
// crash or a restart, only its sum can tell.
static bool slop_state_intact(int fd, const struct stat *st, const SlopStateFile *want) {
    SlopFileId id = slop_state_id(st);
    if (id.size != want->id.size) return false;
    if (slop_state.boot[0] && !memcmp(slop_state.boot, slop_state.seal->boot, sizeof slop_state.boot))
        return slop_same_id(&id, &want->id);
    size_t size = (size_t)st->st_size;
    void *all = mmap(NULL, size, PROT_READ, MAP_PRIVATE, fd, 0);
    if (all == MAP_FAILED) return false;
    SlopSum sum = {0};
    for (size_t at = 0; at < size; at += SLOP_CHUNK)
        sum = slop_state_sum(sum, (uint8_t *)all + at, size - at < SLOP_CHUNK ? size - at : SLOP_CHUNK);
    munmap(all, size);
    return slop_same_sum(sum, want->sum);
}

typedef struct { uint64_t runs, names; } SlopDelta;
typedef struct { uint64_t to, size; } SlopRun; // an address and a number of bytes

static bool slop_state_map(uint8_t *to, uint64_t size, int fd, uint64_t at) {
    return !size || mmap(to, slop_page_up(size), PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_FIXED | MAP_NORESERVE, fd, (off_t)at) == to;
}

// Put a saved heap in place of the empty one.
static bool slop_state_load(WordMap m) {
    const SlopSeal *s = slop_state.seal;
    const SlopImage *i = &s->image, *now = &s->now;
    const uint64_t heap = SLOP_HEAP_WORDS * sizeof(SlWord);
    if (i->low > i->from || i->from > i->to || i->to > now->to || now->to > heap || i->from % SLOP_PAGE
        || i->keys > now->keys || now->keys > SLOP_KEY_SPACE || i->names > now->names
        || i->cap < 16 || (i->cap & (i->cap - 1)) || i->cap > SIZE_MAX / 64 || i->names > i->cap - i->cap / 4
        || now->cap < i->cap || (now->cap & (now->cap - 1)) || now->names > now->cap - now->cap / 4) return false;
    struct stat st;
    int fd = slop_state_open_file("base", s->base.name, &st);
    if (fd < 0) return false;
    int more = -1;
    bool ok = slop_state_intact(fd, &st, &s->base);
    slop_open_keys();
    ok = ok && slop_keys == (uint8_t *)SLOP_KEY_BASE && !m->entries && !m->slots;
    if (ok) {
        // The table grows with realloc, so it has to come from malloc.
        m->entries = malloc((now->cap - now->cap / 4) * sizeof *m->entries);
        m->slots = now->cap == i->cap ? malloc(now->cap * sizeof *m->slots) : slop_zero_array(now->cap, sizeof *m->slots);
        ok = m->entries && m->slots;
    }
    SlopPart part[5];
    if (ok) ok = slop_state_parts(i, m, part) == (uint64_t)st.st_size;
    for (int k = 0; ok && k < 3; ++k) ok = slop_state_map(part[k].data, part[k].size, fd, part[k].at);
    if (ok) ok = slop_state_read(fd, part[3].data, part[3].size, part[3].at);
    if (ok && now->cap == i->cap) ok = slop_state_read(fd, part[4].data, part[4].size, part[4].at);
    if (ok && s->delta.name) {
        more = slop_state_open_file("delta", s->delta.name, &st);
        SlopDelta head;
        ok = more >= 0 && slop_state_intact(more, &st, &s->delta) && slop_state_read(more, &head, sizeof head, 0)
            && head.names == now->names - i->names && head.runs < ((uint64_t)1 << 32);
        size_t list = ok ? (size_t)head.runs * sizeof(SlopRun) : 0;
        SlopRun *runs = ok ? malloc(list + 1) : NULL;
        ok = ok && runs && slop_state_read(more, runs, list, sizeof head);
        uint64_t at = sizeof head + list;
        if (ok) ok = slop_state_read(more, m->entries + i->names, head.names * sizeof *m->entries, at);
        at = slop_page_up(at + head.names * sizeof *m->entries);
        for (size_t k = 0; ok && k < head.runs; ++k) {
            ok = slop_state_read(more, (void *)(uintptr_t)runs[k].to, runs[k].size, at);
            at += runs[k].size;
        }
        free(runs);
    }
    if (ok) {
        m->cap = now->cap;
        m->len = now->names;
        for (size_t k = now->cap == i->cap ? i->names : 0; k < m->len; ++k) {
            size_t slot = m->entries[k].hash & (m->cap - 1);
            while (m->slots[slot]) slot = (slot + 1) & (m->cap - 1);
            m->slots[slot] = k + 1;
        }
        slop_keys_used = now->keys;
    }
    close(fd);
    if (more >= 0) close(more);
    return ok;
}

static char **slop_state_args;
// Start over without a state. The new program replaces this one before anyone
// has seen a word from it.
static _Noreturn void slop_state_again(void) {
    execv("/proc/self/exe", slop_state_args);
    _exit(2);
}
// The disk lost part of a mapped file, or someone cut it short.
static void slop_state_fault(int number) {
    (void)number;
    if (slop_in_copy) _exit(2);
    if (slop_state.answered) _exit(slop_state.code); // Only the saving failed.
    slop_state_again();
}

static inline void sl_state_restart(void) {
    slop_parent_only();
    require(slop_state.resumed && !slop_state.answered, "only a resumed program can start again");
    slop_state_again();
}

static void slop_state_renew(SlopSeal *s);

// 0 for an ordinary run, 1 for a program that goes on from a saved heap, and 2
// plus the exit status when the saved answer still holds and is on stdout.
static size_t sl_state_open(WordHeap h, WordMap m) {
    slop_parent_only();
    (void)h;
    const char *folder = getenv(SLOP_SAVED_STATE);
    if (!folder || !*folder) return 0;
    struct stat st;
    (void)mkdir(folder, 0700);
    int dir = open(folder, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (dir < 0) return 0;
    if (fstat(dir, &st) || st.st_uid != geteuid() || (st.st_mode & 022) || sysconf(_SC_PAGESIZE) != SLOP_PAGE
        || !slop_state_key(&slop_state.sum)) {
        close(dir);
        return 0;
    }
    slop_state.dir = dir;
    slop_state.on = true;
    slop_state_args = slop_argv - 1;
    (void)slop_state_boot(slop_state.boot);
    snprintf(slop_state.key, sizeof slop_state.key, "%016llx%016llx",
             (unsigned long long)slop_state.sum.a, (unsigned long long)slop_state.sum.b);
    bool skip = getenv(SLOP_STATE_SKIP) != NULL;
    unsetenv(SLOP_STATE_SKIP);
    if (skip || !(slop_state.seal = slop_state_read_seal())) return 0;
    SlopSeal *s = slop_state.seal;
    // slop_state_sweep removes the state that nobody has used for longest.
    char name[80];
    slop_state_named(name, sizeof name, "seal", 0);
    (void)utimensat(dir, name, NULL, AT_SYMLINK_NOFOLLOW);
    int answer = slop_state_ask_all(s);
    if (!answer) {
        sl_print_bytes((Bytes){(uint8_t *)(s + 1) + s->records, s->output});
        slop_check_write(fflush(stdout) == 0 && !ferror(stdout), "output error");
        if (slop_state.touched >= SLOP_STATE_TOUCHED) slop_state_renew(s);
        return 2 + s->code % 256;
    }
    if (answer == 3 || !s->base.name) return 0;
    setenv(SLOP_STATE_SKIP, "1", 1);
    struct sigaction act = {.sa_handler = slop_state_fault};
    sigaction(SIGBUS, &act, NULL);
    // Some of the heap may already be in place, so there is no way back from here.
    if (!slop_state_load(m)) slop_state_again();
    slop_state.resumed = true;
    return 1;
}

// Whether the user asked for a state.
static inline bool sl_state_wanted(void) { return slop_state.on; }

// Each change is 's' and the path of a source file, or 'g' and a directory.
static inline Bytes sl_state_changes(void) {
    return slop_copy_bytes(slop_state.changes, slop_state.changes_len);
}

static inline Bytes sl_state_hash(Bytes data) {
    SlopSum s = slop_state_sum((SlopSum){0}, data.data, data.len);
    return slop_copy_bytes((const uint8_t *)&s, sizeof s);
}

// Files on a network can change without a new time.
static bool slop_state_local(const char *path, uint64_t dev) {
    static uint64_t seen[32];
    static size_t count;
    for (size_t i = 0; i < count; ++i) if (seen[i] == dev) return true;
    struct statfs fs;
    if (statfs(path, &fs)) return false;
    switch ((unsigned long)fs.f_type) {
    case 0x6969: case 0x517b: case 0xfe534d42: case 0xff534d42: case 0x65735546: case 0x01021997:
    case 0x00c36400: case 0x5346414f: case 0x73757245: case 0x7461636f: return false;
    }
    if (count < 32) seen[count++] = dev;
    return true;
}

// The program describes a question as its kind, the lengths of the path and of
// the answer in four bytes each, the path and the answer.
typedef struct { uint8_t kind; const uint8_t *path, *answer; uint32_t path_len, answer_len; } SlopAsked;
static bool slop_state_next(Bytes log, size_t *at, SlopAsked *q) {
    if (log.len - *at < 9) return false;
    const uint8_t *p = log.data + *at;
    q->kind = p[0];
    memcpy(&q->path_len, p + 1, 4);
    memcpy(&q->answer_len, p + 5, 4);
    size_t left = log.len - *at - 9;
    if (q->path_len > left || q->answer_len > left - q->path_len) return false;
    q->path = p + 9;
    q->answer = q->path + q->path_len;
    *at += 9 + (size_t)q->path_len + q->answer_len;
    return true;
}
// Questions about the same thing share a group. A file's bytes also say that
// the file is there.
static uint8_t slop_state_group(uint8_t kind) {
    switch (kind) {
    case 'f': case 'F': return 'f';
    case 'd': case 'D': return 'd';
    case 's': case 'c': case 'k': return 's';
    case 'l': case 'g': return 'l';
    }
    return kind;
}

typedef struct { size_t cap, len; size_t *slots; SlopGrow *all; } SlopTable; // offset plus one
static size_t *slop_table_find(SlopTable *t, uint8_t group, const void *path, size_t n) {
    if (t->len * 2 >= t->cap) {
        SlopTable next = {t->cap ? t->cap * 2 : 1024, t->len, NULL, t->all};
        next.slots = slop_zero_array(next.cap, sizeof *next.slots);
        for (size_t i = 0; i < t->cap; ++i) {
            if (!t->slots[i]) continue;
            SlopRecord *r = (SlopRecord *)(t->all->data + t->slots[i] - 1);
            size_t at = slop_key_hash((Bytes){(const uint8_t *)slop_record_path(r), r->path}) + slop_state_group(r->kind);
            while (next.slots[at & (next.cap - 1)]) ++at;
            next.slots[at & (next.cap - 1)] = t->slots[i];
        }
        free(t->slots);
        *t = next;
    }
    size_t at = slop_key_hash((Bytes){path, n}) + group;
    for (;; ++at) {
        size_t *slot = t->slots + (at & (t->cap - 1));
        if (!*slot) return slot;
        SlopRecord *r = (SlopRecord *)(t->all->data + *slot - 1);
        if (r->path == n && slop_state_group(r->kind) == group && !memcmp(slop_record_path(r), path, n)) return slot;
    }
}

static void slop_state_add(SlopGrow *g, SlopTable *t, size_t *slot, const SlopRecord *head, const uint8_t *path,
                           const uint8_t *more, size_t more_len) {
    size_t size = (sizeof *head + head->path + 1 + (more ? more_len + 1 : 0) + 7) & ~(size_t)7;
    *slot = g->len + 1;
    ++t->len;
    uint8_t *p = slop_state_room(g, size);
    memset(p, 0, size);
    SlopRecord r = *head;
    r.size = (uint32_t)size;
    memcpy(p, &r, sizeof r);
    memcpy(p + sizeof r, path, r.path);
    if (more) memcpy(p + sizeof r + r.path + 1, more, more_len);
}

// Turn what the program asked into records, each checked against the disk as it
// is now. With keep, the old records that nothing replaces stay.
static bool slop_state_records(Bytes log, bool keep, SlopGrow *out) {
    SlopTable table = {.all = out}, old = {0};
    SlopGrow before = {0};
    SlopSeal *s = slop_state.seal;
    if (s) {
        before = (SlopGrow){(uint8_t *)(s + 1), s->records, s->records};
        old.all = &before;
        for (size_t at = 0; at < before.len;) {
            SlopRecord *r = (SlopRecord *)(before.data + at);
            size_t *slot = slop_table_find(&old, slop_state_group(r->kind), slop_record_path(r), r->path);
            if (!*slot) { *slot = at + 1; ++old.len; }
            at += r->size;
        }
    }
    uint64_t now = slop_state_now();
    const char *why = NULL;
    SlopAsked q;
    // Bytes first, so that a question about the same file can be left out.
    for (int turn = 0; !why && turn < 2; ++turn) {
        size_t at = 0;
        while (!why && slop_state_next(log, &at, &q)) {
            bool bytes = q.kind == 's' || q.kind == 'c' || q.kind == 'k';
            if (bytes != !turn) continue;
            if (!q.path_len || q.path_len >= PATH_MAX || memchr(q.path, 0, q.path_len)) { why = "path"; break; }
            if (q.kind == 'f') {
                size_t *known = slop_table_find(&table, 's', q.path, q.path_len);
                if (*known) continue;
            }
            size_t *slot = slop_table_find(&table, slop_state_group(q.kind), q.path, q.path_len);
            SlopRecord head = {.path = (uint16_t)q.path_len, .kind = q.kind};
            if (q.kind == 'k') { // The program still uses the bytes that it had.
                if (*slot) continue;
                size_t *had = old.cap ? slop_table_find(&old, 's', q.path, q.path_len) : NULL;
                if (!had || !*had) { why = "unknown file"; break; }
                head = *(SlopRecord *)(before.data + *had - 1);
                slop_state_add(out, &table, slot, &head, q.path, NULL, 0);
                continue;
            }
            if (*slot) {
                SlopRecord *r = (SlopRecord *)(out->data + *slot - 1);
                if (bytes) {
                    if (q.answer_len != sizeof r->sum || memcmp(&r->sum, q.answer, sizeof r->sum)) why = "a file changed";
                    if (q.kind == 'c') r->kind = 'c';
                } else if (q.kind == 'l' && r->kind == 'g') r->kind = 'l';
                else if (q.kind != r->kind && !(q.kind == 'g' && r->kind == 'l')) why = "two answers";
                continue;
            }
            char path[PATH_MAX];
            memcpy(path, q.path, q.path_len);
            path[q.path_len] = 0;
            struct stat st;
            bool there = !stat(path, &st);
            if (there && !slop_state_local(path, (uint64_t)st.st_dev)) { why = "a network"; break; }
            switch (q.kind) {
            case 's': case 'c': {
                SlopSum sum;
                if (q.answer_len != sizeof sum || !slop_state_file(path, &head.id, &sum)) { why = "a file went away"; break; }
                memcpy(&head.sum, q.answer, sizeof head.sum);
                if (slop_same_sum(sum, head.sum)) head.racy = slop_state_fresh(&head.id, now);
                else if (q.kind == 's') head.racy = 1; // The next run sees the new text.
                else why = "a file changed";
                break;
            }
            case 'l': case 'g': {
                SlopSum sum = {0}, seen = slop_state_list(path);
                if (q.answer_len) {
                    sum.a = 1; // The answer starts with a slash.
                    for (size_t i = 1; i < q.answer_len;) {
                        size_t n = strnlen((const char *)q.answer + i + 1, q.answer_len - i - 1);
                        uint8_t kind = q.answer[i];
                        sum = slop_state_name(sum, kind >= '1' && kind <= '3' ? kind : 0, (const char *)q.answer + i + 1, n);
                        i += n + 2;
                    }
                }
                if (!slop_same_sum(sum, seen)) why = "a folder changed";
                head.sum = sum;
                if (there) head.id = slop_state_id(&st);
                head.racy = there && slop_state_fresh(&head.id, now);
                break;
            }
            case 'f': case 'F': case 'd': case 'D': case 'r': break;
            default: why = "a question that can't be asked again";
            }
            if (why) break;
            slop_state_add(out, &table, slot, &head, q.path, q.kind == 'r' ? q.answer : NULL, q.answer_len);
            if (strchr("fFdDr", q.kind) && slop_state_ask((SlopRecord *)(out->data + *slot - 1), now)) why = "an answer changed";
        }
    }
    if (!why && keep) {
        for (size_t at = 0; at < before.len;) {
            SlopRecord *r = (SlopRecord *)(before.data + at);
            at += r->size;
            const char *path = slop_record_path(r);
            size_t *slot = slop_table_find(&table, slop_state_group(r->kind), path, r->path);
            if (*slot) continue;
            slop_state_add(out, &table, slot, r, (const uint8_t *)path,
                           r->kind == 'r' ? (const uint8_t *)path + r->path + 1 : NULL, r->kind == 'r' ? strlen(path + r->path + 1) : 0);
        }
    }
    free(table.slots);
    free(old.slots);
    if (why && getenv("SLOP_STATE_WHY")) fprintf(stderr, "state: not saved, %s: %c %.*s\n", why, q.kind, (int)q.path_len, q.path);
    return !why;
}

static int slop_state_lock(void) {
    char name[80];
    slop_state_named(name, sizeof name, "lock", 0);
    int fd = openat(slop_state.dir, name, O_RDWR | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd >= 0 && flock(fd, LOCK_EX | LOCK_NB)) { close(fd); fd = -1; }
    return fd;
}

static int slop_state_create(const char *kind, uint64_t number) {
    char name[80];
    slop_state_named(name, sizeof name, kind, number);
    return openat(slop_state.dir, name, O_RDWR | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600);
}
static uint64_t slop_state_number(void) {
    uint64_t n = 0;
#ifdef SLOP_OLD_GLIBC
    if (slop_urandom(&n)) n = slop_state_now() ^ (uint64_t)getpid() << 40;
#else
    if (getrandom(&n, sizeof n, 0) != sizeof n) n = slop_state_now() ^ (uint64_t)getpid() << 40;
#endif
    return n | 1;
}
static void slop_state_unlink(const char *kind, uint64_t number) {
    char name[80];
    slop_state_named(name, sizeof name, kind, number);
    (void)unlinkat(slop_state.dir, name, 0);
}

// Publish a seal with its own sum. The caller holds the lock, or accepts that
// the last of two writers wins.
static bool slop_state_seal(SlopSeal *head, const uint8_t *records, const uint8_t *output) {
    size_t size = sizeof *head + head->records + head->output;
    uint8_t *all = malloc(size);
    if (!all) return false;
    memcpy(head->magic, SLOP_STATE_MAGIC, 8);
    head->key = slop_state.sum;
    head->size = size;
    memcpy(all, head, sizeof *head);
    memcpy(all + sizeof *head, records, head->records);
    memcpy(all + sizeof *head + head->records, output, head->output);
    const size_t after = offsetof(SlopSeal, size);
    SlopSum sum = slop_state_sum((SlopSum){0}, all + after, size - after);
    memcpy(all + offsetof(SlopSeal, sum), &sum, sizeof sum);
    uint64_t number = slop_state_number();
    int fd = slop_state_create("seal", number);
    bool ok = fd >= 0 && slop_state_write(fd, all, size, 0);
    if (fd >= 0) ok = !close(fd) && ok;
    free(all);
    char from[80], to[80];
    slop_state_named(from, sizeof from, "seal", number);
    slop_state_named(to, sizeof to, "seal", 0);
    if (ok) ok = !renameat(slop_state.dir, from, slop_state.dir, to);
    if (!ok) (void)unlinkat(slop_state.dir, from, 0);
    return ok;
}

// Save the new times of files that turned out to be the same, unless someone
// else has replaced the state. Nothing looked at the base, so the boot stays.
static void slop_state_renew(SlopSeal *s) {
    signal(SIGXFSZ, SIG_IGN);
    int lock = slop_state_lock();
    if (lock < 0) return;
    SlopSeal *now = slop_state_read_seal();
    if (now && slop_same_sum(now->sum, s->sum))
        (void)slop_state_seal(s, (uint8_t *)(s + 1), (uint8_t *)(s + 1) + s->records);
    free(now);
    close(lock);
}

// Remove files that no seal names, and the oldest of many states.
static void slop_state_sweep(const SlopSeal *live) {
    int fd = openat(slop_state.dir, ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    DIR *dir = fd < 0 ? NULL : fdopendir(fd);
    if (!dir) return;
    char base[80], delta[80];
    slop_state_named(base, sizeof base, "base", live->base.name);
    slop_state_named(delta, sizeof delta, "delta", live->delta.name);
    const uint64_t now = slop_state_now();
    for (bool full = true; full;) {
        char oldest[80] = "", seal[80];
        uint64_t when = UINT64_MAX, bytes = 0;
        size_t seals = 0;
        rewinddir(dir);
        for (struct dirent *e; (e = readdir(dir));) {
            size_t n = strlen(e->d_name);
            struct stat st;
            if (n < 37 || n >= sizeof oldest || fstatat(slop_state.dir, e->d_name, &st, AT_SYMLINK_NOFOLLOW)) continue;
            const bool mine = !strncmp(e->d_name, slop_state.key, 32), whole = e->d_name[32] == '.';
            bool drop = mine && !whole && strcmp(e->d_name, base) && (!live->delta.name || strcmp(e->d_name, delta));
            if (!mine && !whole && slop_state_time(st.st_mtim) + SLOP_STATE_LEFT < now) {
                // The run that wrote this may have been killed before its seal.
                memcpy(seal, e->d_name, 32);
                memcpy(seal + 32, ".seal", 6);
                drop = faccessat(slop_state.dir, seal, F_OK, 0) != 0;
            }
            if (drop) {
                (void)unlinkat(slop_state.dir, e->d_name, 0);
                continue;
            }
            bytes += (uint64_t)st.st_blocks * 512;
            if (mine || strcmp(e->d_name + 32, ".seal")) continue;
            ++seals;
            if (slop_state_time(st.st_mtim) < when) {
                when = slop_state_time(st.st_mtim);
                memcpy(oldest, e->d_name, n + 1);
            }
        }
        full = seals && (seals >= SLOP_STATE_KEPT || bytes > SLOP_STATE_MOST);
        if (!full) break;
        // Without its seal, the rest is of no use to anyone.
        full = !unlinkat(slop_state.dir, oldest, 0);
        rewinddir(dir);
        for (struct dirent *e; (e = readdir(dir));)
            if (!strncmp(e->d_name, oldest, 32)) (void)unlinkat(slop_state.dir, e->d_name, 0);
    }
    closedir(dir);
}

static bool slop_state_finish(int fd, uint64_t size, SlopStateFile *out, bool ok) {
    struct stat st;
    ok = ok && !ftruncate(fd, (off_t)size) && !fstat(fd, &st) && (uint64_t)st.st_size == size;
    ok = !close(fd) && ok;
    if (ok) out->id = slop_state_id(&st);
    return ok;
}

// The rest of a part's last page is zero in memory too, because nothing past the
// end of the heap or of the texts has been used.
static bool slop_state_part(int fd, const SlopPart *p, SlopSum *sum) {
    static uint8_t room[SLOP_CHUNK];
    for (uint64_t at = 0; at < p->size; at += SLOP_CHUNK) {
        const uint8_t *from = p->data + at;
        if (p->size - at < SLOP_CHUNK) {
            memset(room, 0, sizeof room);
            memcpy(room, from, p->size - at);
            from = room;
        }
        *sum = slop_state_sum(*sum, from, SLOP_CHUNK);
        if (!slop_state_write(fd, from, SLOP_CHUNK, p->at + at)) return false;
    }
    return true;
}

static bool slop_state_sum_file(int fd, uint64_t size, SlopSum *sum) {
    static uint8_t room[SLOP_CHUNK];
    *sum = (SlopSum){0};
    for (uint64_t at = 0; at < size; at += sizeof room) {
        size_t n = size - at < sizeof room ? (size_t)(size - at) : sizeof room;
        if (!slop_state_read(fd, room, n, at)) return false;
        *sum = slop_state_sum(*sum, room, n);
    }
    return true;
}

static bool slop_state_base(WordMap m, SlopSeal *head) {
    head->base.name = slop_state_number();
    head->image = head->now;
    int fd = slop_state_create("base", head->base.name);
    if (fd < 0) return false;
    SlopPart part[5];
    uint64_t size = slop_state_parts(&head->image, m, part);
    bool ok = true;
    for (int k = 0; ok && k < 5; ++k) ok = slop_state_part(fd, part + k, &head->base.sum);
    return slop_state_finish(fd, size, &head->base, ok);
}

// List the pages between two addresses that this process has changed since it
// mapped them. The kernel says of each page whether it still belongs to a file.
static bool slop_state_dirty(int map, uint64_t from, uint64_t to, SlopGrow *runs) {
    uint64_t entry[1024];
    for (uint64_t at = from; at < to;) {
        size_t n = (size_t)((to - at + SLOP_PAGE - 1) / SLOP_PAGE);
        if (n > 1024) n = 1024;
        if (!slop_state_read(map, entry, n * sizeof *entry, at / SLOP_PAGE * sizeof *entry)) return false;
        for (size_t i = 0; i < n; ++i, at += SLOP_PAGE) {
            bool here = entry[i] >> 63, swapped = entry[i] >> 62 & 1, file = entry[i] >> 61 & 1;
            if (!swapped && (!here || file)) continue;
            SlopRun *last = runs->len ? (SlopRun *)(runs->data + runs->len) - 1 : NULL;
            if (last && last->to + last->size == at) last->size += SLOP_PAGE;
            else *(SlopRun *)slop_state_room(runs, sizeof *last) = (SlopRun){at, SLOP_PAGE};
        }
    }
    return true;
}

// Save only what changed since the base. When that is much, it takes less time in
// later runs to write a new base, so the result is false.
static bool slop_state_delta(WordMap m, SlopSeal *head) {
    const SlopImage *i = &head->image, *now = &head->now;
    int map = open("/proc/self/pagemap", O_RDONLY | O_CLOEXEC);
    if (map < 0) return false;
    SlopGrow runs = {0};
    uint64_t heap = SLOP_HEAP_BASE, keys = SLOP_KEY_BASE;
    bool ok = slop_state_dirty(map, heap, heap + slop_page_up(i->low), &runs)
        && slop_state_dirty(map, heap + i->from, heap + slop_page_up(i->to), &runs);
    if (ok && slop_page_up(now->to) > slop_page_up(i->to))
        *(SlopRun *)slop_state_room(&runs, sizeof(SlopRun)) = (SlopRun){heap + slop_page_up(i->to), slop_page_up(now->to) - slop_page_up(i->to)};
    ok = ok && slop_state_dirty(map, keys, keys + slop_page_up(i->keys), &runs);
    if (ok && slop_page_up(now->keys) > slop_page_up(i->keys))
        *(SlopRun *)slop_state_room(&runs, sizeof(SlopRun)) = (SlopRun){keys + slop_page_up(i->keys), slop_page_up(now->keys) - slop_page_up(i->keys)};
    close(map);
    uint64_t much = SLOP_CHUNK * 4 + (i->to - i->from) / 4;
    for (size_t k = 0; ok && k < runs.len / sizeof(SlopRun); ++k) {
        uint64_t size = ((SlopRun *)runs.data)[k].size;
        ok = size <= much;
        much -= ok ? size : 0;
    }
    head->delta.name = ok ? slop_state_number() : 0;
    int fd = ok ? slop_state_create("delta", head->delta.name) : -1;
    ok = fd >= 0;
    SlopDelta top = {runs.len / sizeof(SlopRun), now->names - i->names};
    uint64_t at = 0;
    if (ok) ok = slop_state_write(fd, &top, sizeof top, at);
    at += sizeof top;
    if (ok) ok = slop_state_write(fd, runs.data, runs.len, at);
    at += runs.len;
    if (ok) ok = slop_state_write(fd, m->entries + i->names, top.names * sizeof *m->entries, at);
    at = slop_page_up(at + top.names * sizeof *m->entries);
    for (size_t k = 0; ok && k < top.runs; ++k) {
        SlopRun *r = (SlopRun *)runs.data + k;
        ok = slop_state_write(fd, (void *)(uintptr_t)r->to, r->size, at);
        at += r->size;
    }
    free(runs.data);
    if (fd < 0) { head->delta.name = 0; return false; }
    ok = ok && !ftruncate(fd, (off_t)at) && slop_state_sum_file(fd, at, &head->delta.sum);
    ok = slop_state_finish(fd, at, &head->delta, ok);
    if (!ok) {
        slop_state_unlink("delta", head->delta.name);
        head->delta = (SlopStateFile){0};
    }
    return ok;
}

// Print the program's answer, then save the heap for the next run. Whether that
// works never changes the answer. log lists the questions to the disk, keep adds
// them to those of the last run, and used is how much of the heap there is.
static bool sl_state_save(WordHeap h, WordMap m, Bytes log, bool keep, Bytes output, size_t code) {
    slop_parent_only();
    slop_state.code = (int)(code % 256);
    slop_state.answered = true;
    sl_print_bytes(output);
    slop_check_write(fflush(stdout) == 0 && !ferror(stdout), "output error");
    if (!slop_state.on || slop_keys != (uint8_t *)SLOP_KEY_BASE) return false;
    signal(SIGXFSZ, SIG_IGN); // A limit on file sizes would end the program here.
    int lock = slop_state_lock();
    if (lock < 0) return false;
    SlopGrow records = {0};
    bool ok = slop_state_records(log, keep, &records);
    SlopSeal head = {0};
    if (ok) {
        const SlWord *w = slop_heap_data(h);
        head.now = (SlopImage){
            .low = w[60].value * sizeof *w,
            .from = w[61].value * sizeof *w / SLOP_PAGE * SLOP_PAGE,
            .to = w[1].value * sizeof *w,
            .keys = slop_keys_used,
            .names = m->len,
            .cap = m->cap,
        };
        memcpy(head.boot, slop_state.boot, sizeof head.boot);
        head.records = records.len;
        head.output = output.len;
        head.code = code;
        head.whole = head.now.to - head.now.from;
        bool grown = false, done = false;
        if (slop_state.resumed) {
            const SlopSeal *was = slop_state.seal;
            // Half of a heap that has doubled is of no use any more, so the next
            // run is an ordinary one.
            grown = head.whole > was->whole * 2 + SLOP_CHUNK;
            head.base = was->base;
            head.image = was->image;
            head.whole = was->whole;
            done = !grown && slop_state_delta(m, &head);
        }
        if (!grown && !done) {
            head.base = (SlopStateFile){0};
            done = slop_state_base(m, &head);
        }
        ok = done && slop_state_seal(&head, records.data, output.data);
        if (ok) slop_state_sweep(&head);
        else if (grown) slop_state_unlink("seal", 0);
        else {
            if (head.delta.name) slop_state_unlink("delta", head.delta.name);
            else if (head.base.name) slop_state_unlink("base", head.base.name);
        }
    }
    free(records.data);
    close(lock);
    return ok;
}
#endif
