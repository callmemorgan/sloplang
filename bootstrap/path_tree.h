// An immutable snapshot of a directory tree. Records, paths and prefetched
// bytes have stable addresses through program exit. Walkers never publish a
// child until its parent has a slot, even when directories run in parallel.
#ifndef SLOP_PATH_TREE_H
#define SLOP_PATH_TREE_H
#include <stddef.h>

enum {
    // Low flags control visibility, metadata and ordering. Bits 16 and up
    // optionally encode max depth + 1 (the root has depth 0).
    PT_HIDE = 1, PT_IGNORE = 2, PT_STAT = 4, PT_READ = 8, PT_FD_IGNORE = 16,
    PT_SORT = 32, PT_RG_IGNORE = 64, PT_FOLLOW_ROOT = 128, PT_NO_VCS = 256,
    PT_FOLLOW = 512, PT_HIDE_DIRS = 1024, PT_IGNORE_DIRS = 2048,
    PT_TARGET_MODE = 4096, PT_KEEP_DANGLING = 8192, PT_INHERIT = 16384, PT_ONE_FS = 32768
};
enum { PT_ERROR, PT_FILE, PT_DIR, PT_LINK, PT_OTHER };
// Extra policy is separate from the depth and traversal flags.
enum { PT_NO_DOT = 1, PT_NO_EXCLUDE = 2, PT_NO_REQUIRE_GIT = 4, PT_IGNORE_CASE = 8 };

typedef struct {
    uintmax_t dev, inode;
    size_t size, blocks, links, mode, mtime, mtime_ns;
} PtStat;

typedef struct PtItem {
    struct PtItem *parent;
    PtStat *stat;
    Bytes bytes;
    size_t index;
    uint32_t len, offset, depth;
    int error;
    unsigned char kind;
    bool empty;
    char path[];
} PtItem;

typedef struct PtBlock {
    struct PtBlock *next;
    size_t used, capacity;
    _Alignas(max_align_t) unsigned char data[];
} PtBlock;

typedef struct SlPathTree {
    struct SlPathTree *next;
    size_t count, capacity;
    PtItem **items;
    PtBlock *storage;
} *PathTree;

typedef bool (*PtAccept)(const void *, Bytes, size_t);

static inline PtItem *pt_get(PathTree t, size_t index) {
    require(index < t->count, "tree index out of range");
    return t->items[index];
}

static inline size_t sl_tree_len(PathTree t) { return t->count; }
static inline size_t sl_tree_kind(PathTree t, size_t i) { return pt_get(t, i)->kind; }
static inline size_t sl_tree_depth(PathTree t, size_t i) { return pt_get(t, i)->depth; }
static inline size_t sl_tree_parent(PathTree t, size_t i) { return pt_get(t, i)->parent->index; }
static inline size_t sl_tree_error(PathTree t, size_t i) { return (size_t)pt_get(t, i)->error; }
static inline bool sl_tree_empty(PathTree t, size_t i) { return pt_get(t, i)->empty; }

static inline Bytes sl_tree_path(PathTree t, size_t i) {
    const PtItem *p = pt_get(t, i);
    return (Bytes){(const uint8_t *)p->path, p->len};
}

static inline Bytes sl_tree_name(PathTree t, size_t i) {
    const PtItem *p = pt_get(t, i);
    return (Bytes){(const uint8_t *)p->path + p->offset, p->len - p->offset};
}

static inline Bytes sl_tree_bytes(PathTree t, size_t i) {
    const PtItem *p = pt_get(t, i);
    return p->bytes.data ? p->bytes : (Bytes){(const uint8_t *)"", 0};
}

#if !defined(_WIN32)
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <fnmatch.h>
#include <pthread.h>
#include <sys/stat.h>
#include <unistd.h>

// st_mtime names the seconds part of the POSIX modification timestamp.
// Preserve the fractional part even on targets with a narrower usize.
static inline size_t slop_file_mtime(const struct stat *s) {
    uintmax_t seconds = s->st_mtime > 0 ? (uintmax_t)s->st_mtime : 0;
    return seconds > SIZE_MAX ? SIZE_MAX : (size_t)seconds;
}

static inline size_t slop_file_mtime_ns(const struct stat *s) {
#ifdef __APPLE__
    return (size_t)s->st_mtimespec.tv_nsec;
#else
    return (size_t)s->st_mtim.tv_nsec;
#endif
}

#ifdef __linux__
#include <sys/syscall.h>
#include <sys/mman.h>
#if defined(__has_include)
#if __has_include(<linux/openat2.h>)
#include <linux/openat2.h>
#endif
#endif
#endif
#endif

#if defined(AT_FDCWD) && defined(AT_SYMLINK_NOFOLLOW) && defined(O_DIRECTORY) && defined(O_NOFOLLOW)

static PathTree pt_snapshots;

#if UINTMAX_MAX > SIZE_MAX
// A 32-bit target can have 64-bit inode numbers. Reserve the upper half
// of usize for interned identities. Preserve equality across separate walks.
typedef struct { uintmax_t key; size_t id; } PtIdentity;
static PtIdentity *pt_ids;
static size_t pt_id_mask, pt_id_count;
static inline size_t pt_identity(uintmax_t key) {
    if (key <= SIZE_MAX / 2) return (size_t)key;
    if (pt_id_count >= pt_id_mask / 2) {
        size_t mask = pt_id_mask ? add(sl_mul(pt_id_mask, 2), 1) : 63;
        PtIdentity *ids = calloc(add(mask, 1), sizeof *ids);
        require(ids != NULL, "tree identities");
        for (size_t i = 0; i <= pt_id_mask && pt_ids; ++i) {
            if (!pt_ids[i].id) continue;
            size_t pos = (size_t)(pt_ids[i].key ^ (pt_ids[i].key >> 32)) & mask;
            while (ids[pos].id) pos = (pos + 1) & mask;
            ids[pos] = pt_ids[i];
        }
        free(pt_ids);
        pt_ids = ids;
        pt_id_mask = mask;
    }
    size_t pos = (size_t)(key ^ (key >> 32)) & pt_id_mask;
    while (pt_ids[pos].id && pt_ids[pos].key != key) pos = (pos + 1) & pt_id_mask;
    if (!pt_ids[pos].id)
        pt_ids[pos] = (PtIdentity){key, SIZE_MAX - pt_id_count++};
    return pt_ids[pos].id;
}
#else
static inline size_t pt_identity(uintmax_t key) { return (size_t)key; }
#endif

static void pt_free_tree(PathTree t) {
    while (t->storage) {
        PtBlock *b = t->storage;
        t->storage = b->next;
        free(b);
    }
    free(t->items);
    free(t);
}

static void pt_release(void) {
    while (pt_snapshots) {
        PathTree t = pt_snapshots;
        pt_snapshots = t->next;
        pt_free_tree(t);
    }
#if UINTMAX_MAX > SIZE_MAX
    free(pt_ids);
#endif
}

// Each worker has a private arena. Directory tasks may point into another
// worker's arena, but can only observe completed paths and immutable rules.
// A higher rank wins even over a rule in a nearer directory. Zero marks a
// nested repository, where only the two Git rule sources stop applying.
enum { PT_BOUNDARY, PT_EXPLICIT, PT_EXCLUDE, PT_GIT_RULE, PT_DOT_RULE, PT_TOOL_RULE };
typedef struct PtRule {
    struct PtRule *prev;
    char *pattern;
    const char *components_end, *prefix;
    size_t base;
    unsigned priority;
    bool include, directory, rooted, choices;
} PtRule;
typedef struct PtTask {
    struct PtTask *next;
    PtItem *dir;
    PtRule *rules;
    bool repo;
    PtItem **batch;
    size_t count;
} PtTask;
typedef size_t (*PtVisit)(const void *, Bytes, Bytes);
typedef struct {
    PathTree tree;
    PtItem *root;
    int rootfd;
    size_t flags, workers, active, waiting, max_size, policy;
    PtTask *tasks;
    PtVisit visit;
    PtAccept accept, enough;
    const void *context;
    Bytes separator;
    bool wrote_group, custom_rules;
    pthread_mutex_t lock;
    pthread_cond_t ready;
} PtPool;
typedef struct {
    PtPool *pool;
    PtBlock *arena;
    PtItem **items;
    size_t count, capacity;
    PtTask *first, *last;
    uint8_t *listing;
    uint8_t *scratch;
    size_t scratch_cap, sum;
#ifdef SLOP_OUTPUT_GROUPS
    SlopOutputCount written;
#endif
    bool failed;
} PtWorker;

static inline void *pt_alloc(PtWorker *w, size_t size) {
    size_t align = _Alignof(max_align_t);
    size = add(size, align - 1) / align * align;
    PtBlock *b = w->arena;
    if (!b || size > b->capacity - b->used) {
        size_t cap = size > 65536 ? size : 65536;
        b = NULL;
#if defined(MADV_HUGEPAGE) && SIZE_MAX > UINT32_MAX
        // Large immutable snapshots can fault tens of thousands of pages
        // concurrently. Use larger aligned slabs only after the first fills.
        enum { PT_HUGE = 2 * 1024 * 1024 };
        if (w->arena && !w->pool->visit && (w->pool->flags & PT_READ) &&
            cap <= PT_HUGE - sizeof *b) {
            void *slab;
            if (!posix_memalign(&slab, PT_HUGE, PT_HUGE)) {
                (void)madvise(slab, PT_HUGE, MADV_HUGEPAGE);
                cap = PT_HUGE - sizeof *b;
                b = slab;
            }
        }
#endif
        if (!b) b = malloc(add(sizeof *b, cap));
        require(b != NULL, "out of memory");
        b->next = w->arena;
        b->used = 0;
        b->capacity = cap;
        w->arena = b;
    }
    void *p = b->data + b->used;
    b->used += size;
    return p;
}

static inline PtItem **pt_reserve(PtItem **items, size_t *capacity, size_t n) {
    if (n <= *capacity) return items;
    size_t cap = *capacity ? *capacity : 64;
    while (cap < n) cap = add(cap, cap);
    items = realloc(items, sl_mul(cap, sizeof *items));
    require(items != NULL, "out of memory");
    *capacity = cap;
    return items;
}

static inline PtItem *pt_new(PtWorker *w, PtItem *parent, const char *name, size_t n) {
    size_t offset = parent ? parent->len + (size_t)(parent->path[parent->len - 1] != '/') : 0;
    size_t len = add(offset, n);
    require(len <= UINT32_MAX, "tree path too long");
    PtItem *p = pt_alloc(w, add(sizeof *p, add(len, 1)));
    *p = (PtItem){.parent = parent ? parent : p, .len = (uint32_t)len,
                  .depth = parent ? parent->depth + 1 : 0, .offset = (uint32_t)offset};
    if (parent) {
        memcpy(p->path, parent->path, parent->len);
        p->path[offset - 1] = '/';
    }
    memcpy(p->path + offset, name, n);
    p->path[len] = 0;
    return p;
}

static inline void pt_error(PtItem *p, int error) {
    p->error = error;
    p->kind = PT_ERROR;
    p->empty = false;
}

static inline int pt_metadata(PtItem *p, const struct stat *s) {
    if (s->st_size < 0 || (uintmax_t)s->st_size > SIZE_MAX || (uintmax_t)s->st_blocks > SIZE_MAX)
        return EOVERFLOW;
    *p->stat = (PtStat){s->st_dev, s->st_ino, (size_t)s->st_size, (size_t)s->st_blocks,
                        (size_t)s->st_nlink, (size_t)s->st_mode,
                        slop_file_mtime(s), slop_file_mtime_ns(s)};
    p->empty = p->kind == PT_FILE && s->st_size == 0;
    return 0;
}

static inline void pt_stat(PtWorker *w, PtItem *p, int at, const char *name, bool follow) {
    struct stat s;
    if (fstatat(at, name, &s, follow ? 0 : AT_SYMLINK_NOFOLLOW) != 0) {
        int error = errno;
        if (!follow || !(w->pool->flags & PT_KEEP_DANGLING) ||
            fstatat(at, name, &s, AT_SYMLINK_NOFOLLOW) || !S_ISLNK(s.st_mode)) {
            pt_error(p, error);
            return;
        }
    }
    p->kind = S_ISDIR(s.st_mode) ? PT_DIR : S_ISREG(s.st_mode) ? PT_FILE :
              S_ISLNK(s.st_mode) ? PT_LINK : PT_OTHER;
    if (!(w->pool->flags & PT_STAT) &&
        !(p->kind == PT_DIR && (w->pool->flags & (PT_FOLLOW | PT_ONE_FS)))) return;
    p->stat = pt_alloc(w, sizeof *p->stat);
    if (pt_metadata(p, &s)) {
        p->stat = NULL;
        pt_error(p, EOVERFLOW);
        return;
    }
    // For identity-sensitive queries, expose the target mode without
    // replacing the link's size, device, inode or kind.
    if (p->kind == PT_LINK && (w->pool->flags & PT_TARGET_MODE))
        p->stat->mode = fstatat(at, name, &s, 0) == 0 ? (size_t)s.st_mode : 0;
    if (p->kind == PT_DIR && (w->pool->flags & PT_FOLLOW)) {
        for (PtItem *q = p; q->depth;) {
            q = q->parent;
            if (q->stat->dev == s.st_dev && q->stat->inode == s.st_ino) {
                pt_error(p, ELOOP);
                break;
            }
        }
    }
}

static uint8_t *pt_buffer(PtWorker *w, size_t cap, bool transient) {
    if (!transient) return pt_alloc(w, cap);
    if (w->scratch_cap < cap) {
        size_t size = w->scratch_cap ? w->scratch_cap : 65536;
        while (size < cap) size = add(size, size);
        w->scratch = realloc(w->scratch, size);
        require(w->scratch != NULL, "out of memory");
        w->scratch_cap = size;
    }
    return w->scratch;
}

// Read only regular files. Do not trust the directory entry's type, or
// assume a mutable file still has exactly the length returned by fstat.
static Bytes pt_read(PtWorker *w, int at, const char *name, bool follow,
                     int *error, bool transient, PtItem *limited) {
    Bytes empty = {(const uint8_t *)"", 0};
    int fd = openat(at, name, O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOCTTY |
                    (follow ? 0 : O_NOFOLLOW));
    if (fd < 0) {
        *error = errno;
        return empty;
    }
    struct stat s;
    size_t limit = limited && limited->depth ? w->pool->max_size : SIZE_MAX;
    if (fstat(fd, &s) < 0) *error = errno;
    else if (!S_ISREG(s.st_mode)) *error = EINVAL;
    else if (limited) {
        // The path may have changed between enumeration and open. Don't
        // attribute a replacement's bytes to the original file.
        if (s.st_dev != limited->stat->dev || s.st_ino != limited->stat->inode) *error = EAGAIN;
        else *error = pt_metadata(limited, &s);
    }
    if (!*error && limit == SIZE_MAX && (uintmax_t)s.st_size >= SIZE_MAX) *error = EOVERFLOW;
    if (*error || (uintmax_t)s.st_size > limit) {
        close(fd);
        return empty;
    }
    // A pure prefix test can opt out of reading the rest of a large file.
    // Never invoke it for metadata or ignore rules. If the visitor needs
    // more, grow the same worker buffer and continue on this descriptor.
    enum { PT_PREFIX = 65536 };
    bool probe = transient && w->pool->enough && s.st_size > PT_PREFIX;
    size_t cap = probe ? PT_PREFIX + 1 : add((size_t)s.st_size, 1), len = 0;
    uint8_t *data = pt_buffer(w, cap, transient);
    for (;;) {
        if (probe && len == PT_PREFIX) {
            if (w->pool->enough(w->pool->context, (Bytes){data, len}, (size_t)s.st_size)) break;
            probe = false;
            cap = add((size_t)s.st_size, 1);
            data = pt_buffer(w, cap, true);
        }
        if (len == cap) {
            // The initial allocation is size + 1. Filling it signals growth.
            // Check the descriptor again before allocating a larger buffer.
            if (limited) {
                *error = fstat(fd, &s) < 0 ? errno : pt_metadata(limited, &s);
                if (*error || limited->stat->size > limit || len > limit) {
                    if (len > limited->stat->size) limited->stat->size = len;
                    limited->empty = false;
                    close(fd);
                    return empty;
                }
            }
            size_t bigger = cap < 4096 ? 4096 : add(cap, cap);
            if (bigger > limit) bigger = limit + 1;
            uint8_t *next = pt_buffer(w, bigger, transient);
            if (!transient) memcpy(next, data, len);
            data = next;
            cap = bigger;
        }
        size_t chunk = (probe ? PT_PREFIX : cap) - len;
        if (chunk > 0x40000000) chunk = 0x40000000;
        ssize_t n = read(fd, data + len, chunk);
        if (n > 0) {
            len += (size_t)n;
            if (len == (size_t)s.st_size && (size_t)n < chunk) break;
        }
        else if (!n) break;
        else if (errno != EINTR) {
            *error = errno;
            break;
        }
    }
    close(fd);
    if (limited && !*error) {
        limited->stat->size = len;
        limited->empty = len == 0;
    }
    data[len] = 0;
    return *error ? empty : (Bytes){data, len};
}

static inline void pt_file(PtWorker *w, PtItem *p, int at, const char *name, bool follow) {
    PtVisit visit = w->pool->visit;
    PtItem *limited = w->pool->max_size == SIZE_MAX ? NULL : p;
    if (limited && p->depth && p->stat->size > w->pool->max_size) return;
    Bytes bytes = pt_read(w, at, name, follow, &p->error, visit != NULL, limited);
    if (p->error) pt_error(p, p->error);
    else if (!visit) p->bytes = bytes;
#ifdef SLOP_OUTPUT_GROUPS
    else {
        // The descriptor may have grown past the limit during the read.
        // A skipped file is not an empty input to the visitor.
        if (limited && p->depth && p->stat->size > w->pool->max_size) return;
        // The callback borrows this worker's scratch only until it returns.
        Bytes path = {(const uint8_t *)p->path, p->len};
        slop_output_begin();
        size_t value = visit(w->pool->context, path, bytes);
        // Sorted groups go through sl_print_bytes later on the main thread.
        if (!(w->pool->flags & PT_SORT)) slop_account(&w->written, slop_output_size());
        if ((w->pool->flags & PT_SORT) && slop_output_size()) {
            size_t size = slop_output_size();
            uint8_t *storage = pt_alloc(w, size);
            slop_output_finish(storage);
            p->bytes = (Bytes){storage, size};
        } else if (w->pool->separator.len && slop_output_size()) {
            // Pair the joiner and its group under the stream's lock. A
            // callback with no output cannot introduce a stray separator.
            flockfile(stdout);
            Bytes sep = w->pool->separator;
            if (w->pool->wrote_group) {
                require(fwrite(sep.data, 1, sep.len, stdout) == sep.len, "output error");
                slop_account(&w->written, sep.len);
            }
            w->pool->wrote_group = true;
            slop_output_end();
            funlockfile(stdout);
        } else slop_output_end();
        w->sum = add(w->sum, value);
        require(w->sum != SIZE_MAX, "file sum overflow");
    }
#endif
}

// Match ignore patterns bytewise, independent of the process locale.
static void pt_lower(char *s) {
    for (; *s; ++s) if (*s >= 'A' && *s <= 'Z') *s += 'a' - 'A';
}

// Match a rule against the basename or the path relative to its directory.
// A leading slash anchors it; a trailing slash restricts it to directories.
// Reversed lists give the last applicable rule in the nearest file priority.
static PtRule *pt_parse_rules(PtWorker *w, PtRule *rules, char *line, size_t len,
                              size_t base, const char *prefix, unsigned priority) {
    if (!len) return rules;
    bool binary = memchr(line, 0, len) != NULL;
    if (binary && !w->pool->custom_rules) return rules;
    char *limit = line + len;
    if (len >= 3 && !memcmp(line, "\xef\xbb\xbf", 3)) line += 3;
    while (line) {
        char *next = memchr(line, '\n', (size_t)(limit - line));
        size_t n = (size_t)((next ? next : limit) - line);
        if (next) *next++ = 0;
        // A bad line in one input must not truncate later supplied files.
        if (binary && memchr(line, 0, n)) {
            line = next;
            continue;
        }
        if (n && line[n-1] == '\r') line[--n] = 0;
        while (n && line[n-1] == ' ' && (n < 2 || line[n-2] != '\\')) line[--n] = 0;
        bool include = *line == '!';
        if (include) ++line;
        if (*line && (include || *line != '#')) {
            n -= include;
            bool dir = line[n-1] == '/';
            if (dir) line[--n] = 0;
            bool rooted = strchr(line, '/') != NULL;
            if (*line == '/') ++line;
            if (*line) {
                if (w->pool->policy & PT_IGNORE_CASE) pt_lower(line);
                PtRule *rule = pt_alloc(w, sizeof *rule);
                // Split globstars and brace choices by component. Simple names
                // and anchored patterns stay on the fnmatch fast path.
                const char *end = NULL;
                bool choices = w->pool->custom_rules && strchr(line, '{');
                if (choices || (rooted && strstr(line, "**"))) {
                    end = line + strlen(line);
                    for (char *s = line; s != end; ++s) if (*s == '/') *s = 0;
                }
                *rule = (PtRule){rules, line, end, prefix, base, priority, include, dir, rooted, choices};
                rules = rule;
            }
        }
        line = next;
    }
    return rules;
}

static PtRule *pt_rules(PtWorker *w, PtRule *rules, int fd, size_t base,
                        const char *prefix, const char *file, unsigned priority) {
    // Ignore rule files must be ordinary files, never symlinks or FIFOs.
    struct stat st;
    if (fstatat(fd, file, &st, AT_SYMLINK_NOFOLLOW) != 0 || !S_ISREG(st.st_mode)) return rules;
    int error = 0;
    Bytes text = pt_read(w, fd, file, false, &error, false, NULL);
    if (error) w->failed = true;
    return pt_parse_rules(w, rules, (char *)text.data, text.len, base, prefix, priority);
}

// Explicit rules are anchored to the command's working directory. Keep
// root-relative spellings (including "./") untouched in the returned tree.
static size_t pt_explicit_base(const PtItem *root) {
    const char *start = root->path;
    if (*start == '/') {
        char *cwd = getcwd(NULL, 0);
        if (cwd) {
            size_t n = strlen(cwd);
            if (!strncmp(start, cwd, n) && (!start[n] || start[n] == '/')) start += n;
            free(cwd);
        }
    }
    for (;;) {
        while (*start == '/') ++start;
        if (start[0] != '.' || start[1] != '/') break;
        start += 2;
    }
    if (!*start || !strcmp(start, "."))
        return (size_t)root->len + (root->path[root->len - 1] != '/');
    return (size_t)(start - root->path);
}

// Handle a flat choice per component, such as "{src,lib}/**/*.{rs,md}".
// Match alternatives one at a time without materializing a cross product.
static bool pt_choice(const char *part, const char *path) {
    const char *open = strchr(part, '{');
    const char *close = open ? strchr(open + 1, '}') : NULL;
    if (!close || (open > part && open[-1] == '\\')) return !fnmatch(part, path, 0);
    size_t n = strlen(part) + 1, prefix = (size_t)(open - part), tail = strlen(close + 1) + 1;
    char local[512];
    char *pattern = n <= sizeof local ? local : malloc(n);
    require(pattern != NULL, "out of memory");
    memcpy(pattern, part, prefix);
    bool matched = false;
    for (const char *first = open + 1; first < close && !matched;) {
        const char *comma = memchr(first, ',', (size_t)(close - first));
        const char *end = comma ? comma : close;
        size_t width = (size_t)(end - first);
        if (width) {
            memcpy(pattern + prefix, first, width);
            memcpy(pattern + prefix + width, close + 1, tail);
            matched = !fnmatch(pattern, path, 0);
        }
        first = end + 1;
    }
    if (pattern != local) free(pattern);
    return matched;
}

// Match one path component at a time. A complete "**" can absorb zero
// or more components. Retry only the most recent globstar without recursion.
static bool pt_globstar(const PtRule *rule, char *path) {
    const char *part = rule->pattern, *retry = NULL;
    char *remaining = NULL;
    for (;;) {
        if (!path && part > rule->components_end) return true;
        if (path && part <= rule->components_end) {
            if (!strcmp(part, "**")) {
                part += 3;
                if (part > rule->components_end) return true;
                retry = part;
                remaining = path;
                continue;
            }
            char *slash = strchr(path, '/');
            if (slash) *slash = 0;
            bool matched = rule->choices ? pt_choice(part, path) : !fnmatch(part, path, 0);
            if (slash) *slash = '/';
            if (matched) {
                part += strlen(part) + 1;
                path = slash ? slash + 1 : NULL;
                continue;
            }
        }
        if (!retry) return false;
        char *slash = strchr(remaining, '/');
        if (!slash) return false;
        path = remaining = slash + 1;
        part = retry;
    }
}

static inline bool pt_ignored(PtWorker *w, const PtItem *p, PtRule *rule) {
    unsigned best = 0;
    bool ignored = false, vcs = true;
    for (; rule; rule = rule->prev) {
        if (rule->priority == PT_BOUNDARY) {
            vcs = false;
            continue;
        }
        if (!vcs && (rule->priority == PT_EXCLUDE || rule->priority == PT_GIT_RULE)) continue;
        if (best >= rule->priority || (rule->directory && p->kind != PT_DIR)) continue;
        size_t base = rule->rooted ? rule->base : p->offset;
        const char *path = p->path + base;
        char *full = NULL;
        bool fold = (w->pool->policy & PT_IGNORE_CASE) != 0;
        if (fold || rule->components_end || (rule->rooted && rule->prefix)) {
            size_t n = rule->rooted && rule->prefix ? strlen(rule->prefix) + 1 : 0;
            size_t rest = p->len - base;
            full = (char *)pt_buffer(w, add(add(n, rest), 1), true);
            if (n) {
                memcpy(full, rule->prefix, n - 1);
                full[n - 1] = '/';
            }
            memcpy(full + n, path, rest + 1);
            if (fold) pt_lower(full);
            path = full;
        }
        if (rule->components_end ? pt_globstar(rule, full)
                                 : !fnmatch(rule->pattern, path, FNM_PATHNAME)) {
            best = rule->priority;
            ignored = !rule->include;
        }
    }
    return ignored;
}

// Open relative to the original root. No descendant link may silently
// replace a directory after enumeration unless the caller opted in.
static int pt_open_dir(PtPool *pool, const PtItem *dir) {
    if (!dir->depth) return openat(pool->rootfd, ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    const PtItem *root = pool->root;
    const char *name = dir->path + root->len + (root->path[root->len - 1] != '/');
    int flags = O_RDONLY | O_DIRECTORY | O_CLOEXEC;
    if (pool->flags & PT_FOLLOW) return openat(pool->rootfd, name, flags);
    flags |= O_NOFOLLOW;
    if (!strchr(name, '/')) return openat(pool->rootfd, name, flags);
#if defined(SYS_openat2) && defined(RESOLVE_NO_SYMLINKS)
    struct open_how how = {.flags = (uint64_t)flags, .resolve = RESOLVE_NO_SYMLINKS};
    int fd = (int)syscall(SYS_openat2, pool->rootfd, name, &how, sizeof how);
    if (fd >= 0 || (errno != ENOSYS && errno != EINVAL && errno != EPERM &&
                    errno != ENAMETOOLONG)) return fd;
#endif
    // Portable fallback checks each component using an open directory fd.
    char *path = strdup(name);
    require(path != NULL, "out of memory");
    int parent = pool->rootfd;
    for (char *s = path; s;) {
        char *after = strchr(s, '/');
        if (after) *after++ = 0;
        int child = openat(parent, s, flags);
        int saved = errno;
        if (parent != pool->rootfd) close(parent);
        parent = child;
        if (child < 0) {
            free(path);
            errno = saved;
            return -1;
        }
        s = after;
    }
    free(path);
    return parent;
}

static bool pt_control(int fd, const char *name, bool directory) {
    struct stat st;
    if (fstatat(fd, name, &st, AT_SYMLINK_NOFOLLOW) != 0) return false;
    return S_ISREG(st.st_mode) || (directory && S_ISDIR(st.st_mode));
}

// A nested repository ends inheritance of Git rules, but leaves ordinary
// ignore rules alone. A zero-priority marker avoids copying whole lists.
static void pt_push_rules(PtWorker *w, PtTask *job, int fd, const char *prefix,
                          size_t files, bool new_repo) {
    PtRule *rules = job->rules;
    size_t base = (size_t)job->dir->len + (job->dir->path[job->dir->len - 1] != '/');
    size_t policy = w->pool->policy;
    if (new_repo) {
        if (rules && (job->repo || (policy & PT_NO_REQUIRE_GIT))) {
            PtRule *stop = pt_alloc(w, sizeof *stop);
            *stop = (PtRule){.prev = rules};
            rules = stop;
        }
        job->repo = true;
        if (!(policy & PT_NO_EXCLUDE) && (!prefix || (w->pool->flags & PT_INHERIT))) {
            int mode = O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC;
            int git = openat(fd, ".git", mode);
            if (git >= 0) {
                int info = openat(git, "info", mode);
                if (info >= 0) {
                    rules = pt_rules(w, rules, info, base, prefix, "exclude", PT_EXCLUDE);
                    close(info);
                }
                close(git);
            }
        }
    }
    // The opt-in extends to the selected root and its descendants. Git
    // files inherited from ancestors still require a repository there.
    if ((files & 1) && (job->repo || (!prefix && (policy & PT_NO_REQUIRE_GIT))))
        rules = pt_rules(w, rules, fd, base, prefix, ".gitignore", PT_GIT_RULE);
    if ((files & 2) && !(policy & PT_NO_DOT))
        rules = pt_rules(w, rules, fd, base, prefix, ".ignore", PT_DOT_RULE);
    if (files & 4) rules = pt_rules(w, rules, fd, base, prefix, ".fdignore", PT_TOOL_RULE);
    if ((files & 8) && !(policy & PT_NO_DOT))
        rules = pt_rules(w, rules, fd, base, prefix, ".rgignore", PT_TOOL_RULE);
    job->rules = rules;
}

// Looking for a Git marker is sufficient unless callers opt in to reading
// the parent directories' rule files. The user's displayed path stays intact.
static void pt_ancestors(PtWorker *w, PtTask *job) {
    size_t flags = w->pool->flags;
    if (!(flags & (PT_IGNORE | PT_FD_IGNORE | PT_RG_IGNORE))) return;
    char *resolved = realpath(job->dir->path, NULL);
    if (!resolved) return;
    size_t n = add(strlen(resolved), 1);
    char *path = memcpy(pt_alloc(w, n), resolved, n);
    free(resolved);
    for (char *slash = path; slash && slash[1]; slash = strchr(slash + 1, '/')) {
        *slash = 0;
        int fd = open(*path ? path : "/", O_DIRECTORY | O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
        *slash = '/';
        if (fd < 0) continue;
        bool git = (flags & PT_IGNORE) && !(flags & PT_NO_VCS);
        bool marker = git && pt_control(fd, ".git", true);
        size_t files = 0;
        if (flags & PT_INHERIT) {
            if (git && pt_control(fd, ".gitignore", false)) files |= 1;
            if ((flags & PT_IGNORE) && pt_control(fd, ".ignore", false)) files |= 2;
            if ((flags & PT_FD_IGNORE) && pt_control(fd, ".fdignore", false)) files |= 4;
            if ((flags & PT_RG_IGNORE) && pt_control(fd, ".rgignore", false)) files |= 8;
        }
        pt_push_rules(w, job, fd, slash + 1, files, marker);
        close(fd);
    }
}

// Build each job's list privately. A single lock acquisition publishes the
// new slots and enqueues the child work created by this whole directory.
static void pt_queue(PtWorker *w, PtItem *dir, PtRule *rules, bool repo,
                     PtItem **batch, size_t count) {
    PtTask *next = pt_alloc(w, sizeof *next);
    *next = (PtTask){w->first, dir, rules, repo, batch, count};
    if (!w->first) w->last = next;
    w->first = next;
}

static void pt_entries(PtWorker *w, PtItem **items, size_t count, int fd,
                       PtRule *rules, bool repo) {
    size_t flags = w->pool->flags;
    bool follow = (flags & PT_FOLLOW) != 0;
    int error = fd < 0 ? errno : 0;
    w->items = pt_reserve(w->items, &w->capacity, count);
    for (size_t i = 0; i < count; ++i) {
        PtItem *p = items[i];
        const char *name = p->path + p->offset;
        unsigned char listed = p->kind;
        if (error) pt_error(p, error);
        else if ((flags & PT_STAT) || !p->kind ||
                 (p->kind == PT_DIR && (flags & (PT_FOLLOW | PT_ONE_FS))) ||
                 (p->kind == PT_LINK && follow))
            pt_stat(w, p, fd, name, follow);
        // Unknown and followed entries now have their final kind. Recheck
        // a changed kind too, since the path may have been replaced.
        if (w->pool->accept && p->kind && p->kind != listed &&
            !w->pool->accept(w->pool->context,
                             (Bytes){(const uint8_t *)name, p->len - p->offset}, p->kind))
            continue;
        if ((flags & PT_HIDE_DIRS) && name[0] == '.' && p->kind == PT_DIR) continue;
        if (rules && (!(flags & PT_IGNORE_DIRS) || p->kind == PT_DIR) && pt_ignored(w, p, rules))
            continue;
        if (p->kind == PT_DIR) {
            // At a depth limit only a stat query needs to establish whether
            // a directory is empty. We can skip opening it otherwise.
            size_t limit = flags >> 16;
            bool mount = (flags & PT_ONE_FS) && p->stat->dev != w->pool->root->stat->dev;
            if (!mount && (!limit || (size_t)p->depth + 1 < limit || (flags & PT_STAT))) {
                p->index = w->count;
                pt_queue(w, p, rules, repo, NULL, 0);
            }
        } else if ((flags & PT_READ) && p->kind == PT_FILE) pt_file(w, p, fd, name, follow);
        if (p->error) w->failed = true;
        // A fold only publishes entries with buffered output. Their path
        // and output both belong to the arena until all workers have joined.
        if (!w->pool->visit || p->bytes.len) w->items[w->count++] = p;
    }
}

static void pt_visit(PtWorker *w, PtTask *job) {
    PtItem *parent = job->dir;
    int fd = pt_open_dir(w->pool, parent);
    if (job->batch) {
        pt_entries(w, job->batch, job->count, fd, job->rules, job->repo);
        if (fd >= 0) close(fd);
        return;
    }
    if (fd < 0) {
        pt_error(parent, errno);
        return;
    }
#if defined(SYS_getdents64) && defined(__GLIBC__) && defined(_GNU_SOURCE)
    enum { BUFFER_SIZE = 32768 };
    if (!w->listing) w->listing = pt_alloc(w, BUFFER_SIZE);
    size_t cursor = 0, extent = 0;
#else
    DIR *dir = fdopendir(fd);
    if (!dir) {
        pt_error(parent, errno);
        close(fd);
        return;
    }
#endif
    size_t count = 0, flags = w->pool->flags;
    size_t limit = flags >> 16;
    bool marker = false;
    size_t files = 0;
    parent->empty = true;
    for (;;) {
        errno = 0;
#if defined(SYS_getdents64) && defined(__GLIBC__) && defined(_GNU_SOURCE)
        // Reuse a worker-local directory buffer and avoid a lock per entry.
        if (cursor == extent) {
            ssize_t n = syscall(SYS_getdents64, fd, w->listing, BUFFER_SIZE);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) break;
            extent = (size_t)n;
            cursor = 0;
        }
        const uint8_t *record = w->listing + cursor;
        size_t header = offsetof(struct dirent64, d_name);
        require(extent - cursor > header, "incomplete directory record");
        unsigned short span;
        memcpy(&span, record + offsetof(struct dirent64, d_reclen), sizeof span);
        require(span > header && span <= extent - cursor, "invalid directory record");
        cursor += span;
        const char *name = (const char *)record + header;
        const unsigned char type = record[offsetof(struct dirent64, d_type)];
        size_t n = strnlen(name, span - header);
        require(n < span - header, "unterminated directory entry");
#else
        const struct dirent *d = readdir(dir);
        if (!d && errno == EINTR) continue;
        if (!d) break;
        const char *name = d->d_name;
        size_t n = strlen(name);
#if defined(DT_UNKNOWN) && defined(DT_DIR) && defined(DT_REG) && defined(DT_LNK)
        const unsigned char type = d->d_type;
#endif
#endif
        if (limit && parent->depth + 1 >= limit) {
            if (!strcmp(name, ".") || !strcmp(name, "..")) continue;
            parent->empty = false;
            break;
        }
        if (name[0] == '.') {
            if (name[1] == 0 || (name[1] == '.' && name[2] == 0)) continue;
            parent->empty = false;
            if ((flags & PT_IGNORE) && !(flags & PT_NO_VCS) && !strcmp(name, ".git"))
                marker = pt_control(fd, name, true);
            else if ((flags & PT_IGNORE) && !(flags & PT_NO_VCS) && !strcmp(name, ".gitignore"))
                files |= 1;
            else if ((flags & PT_IGNORE) && !strcmp(name, ".ignore")) files |= 2;
            else if ((flags & PT_FD_IGNORE) && !strcmp(name, ".fdignore")) files |= 4;
            else if ((flags & PT_RG_IGNORE) && !strcmp(name, ".rgignore")) files |= 8;
            if (flags & PT_HIDE) continue;
        }
        parent->empty = false;
        unsigned char kind = 0;
#if defined(DT_UNKNOWN) && defined(DT_DIR) && defined(DT_REG) && defined(DT_LNK)
        kind = type == DT_DIR ? PT_DIR : type == DT_REG ? PT_FILE :
               type == DT_LNK ? PT_LINK : type == DT_UNKNOWN ? 0 : PT_OTHER;
#endif
        // Control files and physical emptiness still count when a filter
        // prunes a subtree. A followed link needs its target kind first.
        if (w->pool->accept) {
            if (kind == PT_LINK && (flags & PT_FOLLOW)) kind = 0;
            if (kind && !w->pool->accept(w->pool->context, (Bytes){(const uint8_t *)name, n}, kind))
                continue;
        }
        PtItem *entry = pt_new(w, parent, name, n);
        entry->kind = kind;
        w->items = pt_reserve(w->items, &w->capacity, add(count, 1));
        w->items[count++] = entry;
    }
    if (errno) pt_error(parent, errno);
    if (files || marker) pt_push_rules(w, job, fd, NULL, files, marker);

    // A single large directory should not serialize all reads or stats.
    size_t chunk = flags & PT_READ ? 32 : 256;
    // A flat directory of expensive files can otherwise produce only
    // one or two tasks. Spread the first batch over available workers.
    if (w->pool->visit && parent == w->pool->root && count >= 8 &&
        count < w->pool->workers * chunk)
        chunk = (count + w->pool->workers - 1) / w->pool->workers;
    if (w->pool->workers > 1 && count > chunk && (flags & (PT_STAT | PT_READ))) {
        size_t bytes = sl_mul(count, sizeof *w->items);
        PtItem **batch = memcpy(pt_alloc(w, bytes), w->items, bytes);
        for (size_t start = 0; start < count; start += chunk) {
            size_t n = count - start;
            pt_queue(w, parent, job->rules, job->repo, batch + start, n < chunk ? n : chunk);
        }
    } else pt_entries(w, w->items, count, fd, job->rules, job->repo);
#if defined(SYS_getdents64) && defined(__GLIBC__) && defined(_GNU_SOURCE)
    close(fd);
#else
    closedir(dir);
#endif
}

static inline void pt_publish(PtWorker *w) {
    PtPool *pool = w->pool;
    PathTree t = pool->tree;
    if (w->count) {
        // Only a directory that gets visited can be a parent. Fix its index
        // before dispatch, avoiding a serial pass over the full unsorted tree.
        if (!pool->visit)
            for (PtTask *j = w->first; j; j = j->next) j->dir->index += t->count;
        t->items = pt_reserve(t->items, &t->capacity, add(t->count, w->count));
        memcpy(t->items + t->count, w->items, w->count * sizeof *w->items);
        t->count += w->count;
    }
    w->count = 0;
    if (w->first) {
        w->last->next = pool->tasks;
        pool->tasks = w->first;
        w->first = w->last = NULL;
    }
}

static void pt_finish_worker(PtWorker *w) {
    free(w->scratch);
    w->scratch = NULL;
#ifdef SLOP_OUTPUT_GROUPS
    if (w->pool->visit) slop_output_release();
#endif
}

static inline void *pt_worker(void *context) {
    PtWorker *w = context;
    PtPool *pool = w->pool;
    pthread_mutex_lock(&pool->lock);
    for (;;) {
        while (!pool->tasks && pool->active) {
            ++pool->waiting;
            pthread_cond_wait(&pool->ready, &pool->lock);
            --pool->waiting;
        }
        if (!pool->tasks) break;
        PtTask *task = pool->tasks;
        pool->tasks = task->next;
        ++pool->active;
        pthread_mutex_unlock(&pool->lock);
        pt_visit(w, task);
        if (task->dir->error) w->failed = true;
        pthread_mutex_lock(&pool->lock);
        --pool->active;
        pt_publish(w);
        if (pool->waiting && (!pool->active || (pool->tasks && pool->tasks->next)))
            pthread_cond_broadcast(&pool->ready);
    }
    pthread_mutex_unlock(&pool->lock);
    pt_finish_worker(w);
    return NULL;
}

static int pt_path_compare(const void *a, const void *b) {
    const PtItem *left = *(PtItem *const *)a, *right = *(PtItem *const *)b;
    return strcmp(left->path, right->path);
}

static inline PathTree pt_walk_rules(Bytes path, size_t flags, size_t workers, size_t max_size,
                                     const void *context, PtVisit visit, size_t *sum, Bytes separator,
                                     PtAccept accept, PtAccept enough, size_t policy, const Bytes *rules) {
    require(!sl_contains(path, 0), "NUL in tree path");
#ifdef SLOP_OUTPUT_GROUPS
    require(!slop_workers_active, "nested parallel traversal");
#endif
    PathTree t = calloc(1, sizeof *t);
    require(t != NULL, "out of memory");
    if (!workers) {
        long cpus = sysconf(_SC_NPROCESSORS_ONLN);
        workers = cpus > 0 ? (size_t)cpus : 1;
    }
    enum { PT_MAX_WORKERS = 32 };
    if (workers > PT_MAX_WORKERS) workers = PT_MAX_WORKERS;
    PtPool pool = {.tree = t, .flags = flags, .workers = workers, .max_size = max_size,
                   .visit = visit, .accept = accept, .enough = enough, .context = context, .separator = separator,
                   .policy = policy, .custom_rules = rules != NULL,
                   .lock = PTHREAD_MUTEX_INITIALIZER, .ready = PTHREAD_COND_INITIALIZER};
    PtWorker team[PT_MAX_WORKERS] = {{.pool = &pool}};
    size_t used = 1;
    while (path.len > 1 && path.data[path.len - 1] == '/') --path.len;
    PtItem *root = pt_new(team, NULL, (const char *)path.data, path.len);
    pool.root = root;
    char *slash = strrchr(root->path, '/');
    if (slash && slash[1]) root->offset = (uint32_t)(slash + 1 - root->path);
    t->items = pt_reserve(NULL, &t->capacity, 1);
    t->items[t->count++] = root;
    bool follow = (flags & PT_FOLLOW_ROOT) != 0;
    pt_stat(team, root, AT_FDCWD, root->path, follow);
    if (root->kind == PT_FILE && (flags & PT_READ)) {
        pt_file(team, root, AT_FDCWD, root->path, follow);
    } else if (root->kind == PT_DIR) {
        pool.rootfd = open(root->path, O_RDONLY | O_DIRECTORY | O_CLOEXEC |
                          (follow ? 0 : O_NOFOLLOW));
        if (pool.rootfd < 0) pt_error(root, errno);
        else {
            PtTask initial = {.dir = root};
            if (rules && rules->len) {
                // Parsing splits the lines in place. Never modify or retain
                // caller-owned bytes, which may be a slice or read-only data.
                char *copy = pt_alloc(team, add(rules->len, 1));
                memcpy(copy, rules->data, rules->len);
                copy[rules->len] = 0;
                initial.rules = pt_parse_rules(team, NULL, copy, rules->len,
                                               pt_explicit_base(root), NULL, PT_EXPLICIT);
            }
            pt_ancestors(team, &initial);
            pool.tasks = &initial;
            // Skip thread startup on small trees and single-directory chains.
            while (pool.tasks && (workers == 1 || !pool.tasks->next)) {
                PtTask *task = pool.tasks;
                pool.tasks = task->next;
                pt_visit(team, task);
                if (task->dir->error) team->failed = true;
                pt_publish(team);
            }
            if (pool.tasks) {
                pthread_t threads[PT_MAX_WORKERS];
#ifdef SLOP_OUTPUT_GROUPS
                slop_workers_active = true;
#endif
                while (used < workers) {
                    team[used].pool = &pool;
                    if (pthread_create(&threads[used], NULL, pt_worker, team + used)) break;
                    ++used;
                }
                pt_worker(team);
                for (size_t i = 1; i < used; ++i)
                    require(!pthread_join(threads[i], NULL), "joining traversal thread");
#ifdef SLOP_OUTPUT_GROUPS
                slop_workers_active = false;
#endif
            }
            close(pool.rootfd);
        }
    }
    pthread_mutex_destroy(&pool.lock);
    pthread_cond_destroy(&pool.ready);
    if (team->scratch) pt_finish_worker(team);
    bool failed = root->error != 0;
    size_t total = 0;
    for (size_t i = 0; i < used; ++i) {
#ifdef SLOP_OUTPUT_GROUPS
        slop_account(&slop_written, team[i].written.bytes);
        if (team[i].written.overflow) slop_written.overflow = true;
#endif
        failed = failed || team[i].failed;
        total = add(total, team[i].sum);
        require(total != SIZE_MAX, "file sum overflow");
        free(team[i].items);
        PtBlock *b = team[i].arena;
        if (!b) continue;
        while (b->next) b = b->next;
        b->next = t->storage;
        t->storage = team[i].arena;
    }
    if ((flags & PT_SORT) && t->count > 1)
        qsort(t->items, t->count, sizeof *t->items, pt_path_compare);
    if (visit) {
        // As in immediate mode, successful files still produce output if
        // another file failed. SIZE_MAX reports the incomplete traversal.
        if (flags & PT_SORT) {
            for (size_t i = 0; i < t->count; ++i) {
                Bytes group = t->items[i]->bytes;
                if (!group.len) continue;
                if (pool.wrote_group && separator.len) sl_print_bytes(separator);
                sl_print_bytes(group);
                pool.wrote_group = true;
            }
        }
        *sum = failed ? SIZE_MAX : total;
        pt_free_tree(t);
        return NULL;
    }
    if (flags & PT_SORT) {
        for (size_t i = 0; i < t->count; ++i) t->items[i]->index = i;
    }
    if (!pt_snapshots) require(!atexit(pt_release), "registering tree cleanup");
    t->next = pt_snapshots;
    return pt_snapshots = t;
}

static inline PathTree pt_walk(Bytes path, size_t flags, size_t workers, size_t max_size,
                               const void *context, PtVisit visit, size_t *sum, Bytes separator,
                               PtAccept accept) {
    return pt_walk_rules(path, flags, workers, max_size, context, visit, sum, separator,
                         accept, NULL, 0, NULL);
}

static inline PathTree sl_scan_tree_rules(Bytes root, size_t flags, size_t jobs, size_t max_size,
                                          size_t policy, Bytes rules) {
    if (flags & PT_READ) flags |= PT_STAT;
    return pt_walk_rules(root, flags, jobs, max_size, NULL, NULL, NULL, (Bytes){0},
                         NULL, NULL, policy, &rules);
}

static inline PathTree sl_scan_tree(Bytes path, size_t flags, size_t workers) {
    return pt_walk(path, flags, workers, SIZE_MAX, NULL, NULL, NULL, (Bytes){0}, NULL);
}

static inline PathTree slop_scan_tree_if(Bytes root, size_t flags, size_t jobs,
                                         const void *context, PtAccept accept) {
    require(accept != NULL, "missing tree predicate");
    return pt_walk(root, flags, jobs, SIZE_MAX, context, NULL, NULL, (Bytes){0}, accept);
}

// A limited prefetch always records sizes. Oversized descendants retain their
// metadata and regular-file kind but have no content. Explicit roots are exempt.
static inline PathTree sl_scan_tree_limited(Bytes path, size_t flags, size_t workers, size_t max_size) {
    if (flags & PT_READ) flags |= PT_STAT;
    return pt_walk(path, flags, workers, max_size, NULL, NULL, NULL, (Bytes){0}, NULL);
}

#ifdef SLOP_OUTPUT_GROUPS
static inline size_t slop_probe_files(Bytes root, size_t flags, size_t jobs, const void *context,
                                      PtAccept enough, PtVisit visit) {
    require(enough && visit, "missing file callback");
    size_t sum;
    pt_walk_rules(root, flags | PT_READ, jobs, SIZE_MAX, context, visit, &sum, (Bytes){0},
                  NULL, enough, 0, NULL);
    return sum;
}

static inline size_t slop_walk_files(Bytes root, size_t flags, size_t jobs, size_t max_size,
                                     Bytes separator, const void *context, PtAccept accept, PtVisit visit) {
    require(accept && visit, "missing file callback");
    if (max_size != SIZE_MAX) flags |= PT_STAT;
    size_t sum;
    pt_walk(root, flags | PT_READ, jobs, max_size, context, visit, &sum, separator, accept);
    return sum;
}

static inline size_t slop_sum_files(Bytes root, size_t flags, size_t jobs,
                                    const void *context, PtVisit visit) {
    require(visit != NULL, "missing file visitor");
    size_t sum;
    pt_walk(root, flags | PT_READ, jobs, SIZE_MAX, context, visit, &sum, (Bytes){0}, NULL);
    return sum;
}

static inline size_t slop_sum_files_joined(Bytes root, size_t flags, size_t jobs, Bytes separator,
                                           const void *context, PtVisit visit) {
    require(visit != NULL, "missing file visitor");
    size_t sum;
    pt_walk(root, flags | PT_READ, jobs, SIZE_MAX, context, visit, &sum, separator, NULL);
    return sum;
}

static inline size_t slop_sum_files_limited(Bytes root, size_t flags, size_t jobs, size_t max_size,
                                            const void *context, PtVisit visit) {
    require(visit != NULL, "missing file visitor");
    size_t sum;
    pt_walk(root, flags | PT_READ | PT_STAT, jobs, max_size, context, visit, &sum, (Bytes){0}, NULL);
    return sum;
}
#endif
#else
static inline size_t pt_identity(uintmax_t key) { return (size_t)key; }
static inline PathTree sl_scan_tree(Bytes path, size_t flags, size_t workers) {
    (void)path; (void)flags; (void)workers;
    require(false, "directory traversal requires POSIX");
    return NULL;
}
static inline PathTree sl_scan_tree_limited(Bytes path, size_t flags, size_t workers, size_t max_size) {
    (void)max_size;
    return sl_scan_tree(path, flags, workers);
}
static inline PathTree sl_scan_tree_rules(Bytes root, size_t flags, size_t jobs, size_t max_size,
                                          size_t policy, Bytes rules) {
    (void)policy; (void)rules;
    return sl_scan_tree_limited(root, flags, jobs, max_size);
}
static inline PathTree slop_scan_tree_if(Bytes root, size_t flags, size_t jobs,
                                         const void *context, PtAccept accept) {
    (void)context; (void)accept;
    return sl_scan_tree(root, flags, jobs);
}
#endif

static inline size_t sl_tree_size(PathTree t, size_t i) {
    PtStat *s = pt_get(t, i)->stat;
    return s ? s->size : 0;
}
static inline size_t sl_tree_blocks(PathTree t, size_t i) {
    PtStat *s = pt_get(t, i)->stat;
    return s ? s->blocks : 0;
}
static inline size_t sl_tree_links(PathTree t, size_t i) {
    PtStat *s = pt_get(t, i)->stat;
    return s ? s->links : 0;
}
static inline size_t sl_tree_mode(PathTree t, size_t i) {
    PtStat *s = pt_get(t, i)->stat;
    return s ? s->mode : 0;
}
static inline size_t sl_tree_mtime(PathTree t, size_t i) {
    PtStat *s = pt_get(t, i)->stat;
    return s ? s->mtime : 0;
}
static inline size_t sl_tree_mtime_ns(PathTree t, size_t i) {
    PtStat *s = pt_get(t, i)->stat;
    return s ? s->mtime_ns : 0;
}
static inline size_t sl_tree_dev(PathTree t, size_t i) {
    PtStat *s = pt_get(t, i)->stat;
    return s ? pt_identity(s->dev) : 0;
}
static inline size_t sl_tree_inode(PathTree t, size_t i) {
    PtStat *s = pt_get(t, i)->stat;
    return s ? pt_identity(s->inode) : 0;
}
#endif
