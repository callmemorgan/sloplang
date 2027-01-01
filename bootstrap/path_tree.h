// An immutable snapshot of a directory tree. Records, paths and prefetched
// bytes have stable addresses through program exit. Walkers never publish a
// child until its parent has a slot, even when directories run in parallel.
#ifndef SLOP_PATH_TREE_H
#define SLOP_PATH_TREE_H
#include <stddef.h>
#ifdef SLOP_OUTPUT_GROUPS
#include "collections.h"
#endif

enum {
    // Low flags control visibility, metadata and ordering. Bits 16 and up
    // optionally encode max depth + 1 (the root has depth 0).
    PT_HIDE = 1, PT_STAT = 4, PT_READ = 8,
    PT_SORT = 32, PT_FOLLOW_ROOT = 128,
    PT_FOLLOW = 512, PT_HIDE_DIRS = 1024,
    PT_TARGET_MODE = 4096, PT_KEEP_DANGLING = 8192, PT_ONE_FS = 32768
};
// The policy word starts with the four rule bits from path_ignore.h.
enum { PT_VISIT_ONCE = 16 };
enum { PT_ERROR, PT_FILE, PT_DIR, PT_LINK, PT_OTHER };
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
    bool empty, late; // An earlier name holds the entries of a late directory.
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
typedef size_t (*PtVisit)(const void *, Bytes, Bytes);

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

#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <sys/stat.h>
#include <unistd.h>
#ifdef _WIN32
#include "win32_dir.h"
typedef SlopWinStat PtStatus;
#else
#include <dirent.h>
#include <fnmatch.h>
typedef struct stat PtStatus;
#endif

// st_mtime names the seconds part of the POSIX modification timestamp.
// Preserve the fractional part even on targets with a narrower usize.
static inline size_t slop_file_mtime(const PtStatus *s) {
    uintmax_t seconds = s->st_mtime > 0 ? (uintmax_t)s->st_mtime : 0;
    return seconds > SIZE_MAX ? SIZE_MAX : (size_t)seconds;
}

static inline size_t slop_file_mtime_ns(const PtStatus *s) {
    if (s->st_mtime < 0) return 0;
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
typedef struct PtFilter PtFilter;
typedef struct PtTask {
    struct PtTask *next;
    PtItem *dir;
    const PtFilter *filter;
    PtItem **batch;
    size_t count;
} PtTask;
typedef struct {
    PathTree tree;
    PtItem *root;
    int rootfd;
    size_t flags, workers, active, waiting, max_size, policy;
    PtTask *tasks;
    PtVisit visit;
    PtAccept accept, enough;
    const void *context;
    Bytes separator, cwd;
    bool wrote_group, custom_rules;
    // With PT_VISIT_ONCE, the first name found so far for each directory.
    PtItem **names;
    size_t name_mask, name_count, relisted;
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
    PtItem *failure, *unread; // An entry, and an ignore file.
} PtWorker;

#ifdef SLOP_OUTPUT_GROUPS
// Only the program thread publishes and reads this record. A walk can end
// inside scratch, so retain one reusable path in the root arena. Readers
// get an immutable copy in their own scope, never a pointer into the tree.
static struct {
    Buffer path;
    size_t total, error;
} pt_last_walk;

static inline void pt_record_walk(size_t total, const PtItem *failure) {
    pt_last_walk.total = total;
    pt_last_walk.error = failure ? (size_t)failure->error : 0;
    if (!failure) return;
    if (!pt_last_walk.path) pt_last_walk.path = slop_buffer_in(&slop_root_arena);
    sl_buf_clear(pt_last_walk.path);
    sl_buf_append(pt_last_walk.path, (Bytes){(const uint8_t *)failure->path, failure->len});
}

static inline Bytes sl_0N_file_walk_status(Words info) {
    sl_word_set(info, 0, pt_last_walk.total);
    sl_word_set(info, 1, pt_last_walk.error);
    return pt_last_walk.error ? sl_buf_bytes(pt_last_walk.path) : (Bytes){(const uint8_t *)"", 0};
}
#endif

static inline void *pt_try_alloc(PtWorker *w, size_t size) {
    size_t align = _Alignof(max_align_t);
    if (size > PTRDIFF_MAX - (align - 1)) return NULL;
    size = (size + align - 1) / align * align;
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
        if (!b) return NULL;
        b->next = w->arena;
        b->used = 0;
        b->capacity = cap;
        w->arena = b;
    }
    void *p = b->data + b->used;
    b->used += size;
    return p;
}

static inline void *pt_alloc(PtWorker *w, size_t size) {
    void *p = pt_try_alloc(w, size);
    require(p != NULL, "out of memory");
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

// Every path in a tree uses slashes, whatever the spelling of its root.
static inline bool pt_absolute(const char *path) {
#ifdef _WIN32
    if (path[0] && path[1] == ':') return true;
#endif
    return *path == '/';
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

// A directory that cannot be listed is still a directory. Its kind reports
// the failure, so keep its type in the mode, even without other metadata.
static inline void pt_unlisted(PtWorker *w, PtItem *dir, int error) {
    pt_error(dir, error);
    if (dir->stat) return;
    dir->stat = pt_alloc(w, sizeof *dir->stat);
    *dir->stat = (PtStat){.mode = S_IFDIR};
}

// A narrow usize holds SIZE_MAX for a larger size, as it does for times.
// The rest of the entry stays valid, and pt_read refuses such a file.
static inline size_t pt_size(intmax_t n) {
    return n < 0 || (uintmax_t)n > SIZE_MAX ? SIZE_MAX : (size_t)n;
}

static inline void pt_metadata(PtItem *p, const PtStatus *s) {
    *p->stat = (PtStat){s->st_dev, s->st_ino, pt_size(s->st_size), pt_size(s->st_blocks),
                        (size_t)s->st_nlink, (size_t)s->st_mode,
                        slop_file_mtime(s), slop_file_mtime_ns(s)};
    p->empty = p->kind == PT_FILE && s->st_size == 0;
}

static inline void pt_stat(PtWorker *w, PtItem *p, int at, const char *name, bool follow) {
    PtStatus s;
    if (fstatat(at, name, &s, follow ? 0 : AT_SYMLINK_NOFOLLOW) != 0) {
        int error = errno;
        if (error != ENOENT || !follow || !(w->pool->flags & PT_KEEP_DANGLING) ||
            fstatat(at, name, &s, AT_SYMLINK_NOFOLLOW) || !S_ISLNK(s.st_mode)) {
            // Without PT_STAT, only the device and inode are missing here.
            if (p->kind == PT_DIR && !(w->pool->flags & PT_STAT)) pt_unlisted(w, p, error);
            else pt_error(p, error);
            return;
        }
    }
    p->kind = S_ISDIR(s.st_mode) ? PT_DIR : S_ISREG(s.st_mode) ? PT_FILE :
              S_ISLNK(s.st_mode) ? PT_LINK : PT_OTHER;
    if (!(w->pool->flags & PT_STAT) &&
        !(p->kind == PT_DIR && (w->pool->flags & (PT_FOLLOW | PT_ONE_FS)))) return;
    p->stat = pt_alloc(w, sizeof *p->stat);
    pt_metadata(p, &s);
    // For identity-sensitive queries, expose the target mode without
    // replacing the link's size, device, inode or kind.
    if (p->kind == PT_LINK && (w->pool->flags & PT_TARGET_MODE))
        p->stat->mode = fstatat(at, name, &s, 0) == 0 ? (size_t)s.st_mode : 0;
    if (p->kind == PT_DIR && (w->pool->flags & PT_FOLLOW)) {
        for (PtItem *q = p; q->depth;) {
            q = q->parent;
            if (q->stat->dev == (uintmax_t)s.st_dev && q->stat->inode == s.st_ino) {
                pt_error(p, ELOOP);
                break;
            }
        }
    }
}

// One huge file must not end the walk, so a failure returns NULL.
static uint8_t *pt_buffer(PtWorker *w, size_t cap, bool transient) {
    if (!transient) return pt_try_alloc(w, cap);
    if (cap > PTRDIFF_MAX) return NULL;
    if (w->scratch_cap < cap) {
        size_t size = w->scratch_cap ? w->scratch_cap : 65536;
        // Close to the largest object, rounding up would ask for too much.
        while (size < cap) size = size > PTRDIFF_MAX / 4 ? cap : size * 2;
        uint8_t *next = realloc(w->scratch, size);
        if (!next) return NULL;
        w->scratch = next;
        w->scratch_cap = size;
    }
    return w->scratch;
}

// Some generated files, such as /proc/self/pagemap, are practically endless.
// They report no size, so stop reading one that gets this large.
#ifndef PT_GENERATED
#define PT_GENERATED (64 << 20)
#endif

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
    PtStatus s;
    size_t limit = limited && limited->depth ? w->pool->max_size : SIZE_MAX;
    if (fstat(fd, &s) < 0) *error = errno;
    else if (!S_ISREG(s.st_mode)) *error = EINVAL;
    else if (limited) {
        // The path may have changed between enumeration and open. Don't
        // attribute a replacement's bytes to the original file.
        if ((uintmax_t)s.st_dev != limited->stat->dev || s.st_ino != limited->stat->inode) *error = EAGAIN;
        else pt_metadata(limited, &s);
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
    // Generated files report no size, and some answer only one read at
    // offset zero. Give it room in scratch, then keep just what came back.
    bool keep = !s.st_size && !transient;
    if (!s.st_size) {
        cap = limit < 4096 ? limit + 1 : 4096;
        transient = true;
    }
    uint8_t *data = pt_buffer(w, cap, transient);
    while (data) {
        if (probe && len == PT_PREFIX) {
            if (w->pool->enough(w->pool->context, (Bytes){data, len}, (size_t)s.st_size)) break;
            probe = false;
            cap = add((size_t)s.st_size, 1);
            data = pt_buffer(w, cap, true);
            continue;
        }
        if (len == cap) {
            // The initial allocation is size + 1. Filling it signals growth.
            // Check the descriptor again before allocating a larger buffer.
            if (limited) {
                if (fstat(fd, &s) < 0) *error = errno;
                else pt_metadata(limited, &s);
                if (*error || limited->stat->size > limit || len > limit) {
                    if (len > limited->stat->size) limited->stat->size = len;
                    limited->empty = false;
                    close(fd);
                    return empty;
                }
            }
            if (!s.st_size && len >= PT_GENERATED) {
                *error = EFBIG;
                break;
            }
            size_t bigger = cap < 4096 ? 4096 : (cap > (size_t)PTRDIFF_MAX / 2 ? (size_t)PTRDIFF_MAX : cap * 2);
            if (limit < (size_t)PTRDIFF_MAX && bigger > limit) bigger = limit + 1;
            if (bigger <= cap) {
                *error = ENOMEM;
                break;
            }
            uint8_t *next = pt_buffer(w, bigger, transient);
            if (next && !transient) memcpy(next, data, len);
            data = next;
            cap = bigger;
            continue;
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
    if (data && keep && !*error) {
        uint8_t *kept = pt_try_alloc(w, add(len, 1));
        data = kept ? memcpy(kept, data, len) : NULL;
    }
    if (!data) *error = ENOMEM;
    if (*error) return empty;
    if (limited) {
        limited->stat->size = len;
        limited->empty = len == 0;
    }
    data[len] = 0;
    return (Bytes){data, len};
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

#include "path_ignore.h"

// Open relative to the original root. No descendant link may silently
// replace a directory after enumeration unless the caller opted in.
static int pt_open_dir(PtPool *pool, const PtItem *dir) {
    // Reopening "." would need search permission. The root is listed only
    // once, so its duplicates can share an offset.
    if (!dir->depth) return fcntl(pool->rootfd, F_DUPFD_CLOEXEC, 0);
    const PtItem *root = pool->root;
    const char *name = dir->path + root->len + (root->path[root->len - 1] != '/');
    int flags = O_RDONLY | O_DIRECTORY | O_CLOEXEC;
    if (pool->flags & PT_FOLLOW) {
        int fd = openat(pool->rootfd, name, flags);
        // One lookup only follows so many links. With PT_VISIT_ONCE, the first
        // name of a directory must not fail where a later one would work.
        if (fd >= 0 || !(pool->policy & PT_VISIT_ONCE) ||
            (errno != ELOOP && errno != ENAMETOOLONG)) return fd;
    } else {
        flags |= O_NOFOLLOW;
        if (!strchr(name, '/')) return openat(pool->rootfd, name, flags);
#if defined(SYS_openat2) && defined(RESOLVE_NO_SYMLINKS)
        struct open_how how = {.flags = (uint64_t)flags, .resolve = RESOLVE_NO_SYMLINKS};
        int fd = (int)syscall(SYS_openat2, pool->rootfd, name, &how, sizeof how);
        if (fd >= 0 || (errno != ENOSYS && errno != EINVAL && errno != EPERM &&
                        errno != ENAMETOOLONG)) return fd;
#endif
    }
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

// Build each job's list privately. A single lock acquisition publishes the
// new slots and enqueues the child work created by this whole directory.
static void pt_queue(PtWorker *w, PtItem *dir, const PtFilter *filter,
                     PtItem **batch, size_t count) {
    PtTask *next = pt_alloc(w, sizeof *next);
    *next = (PtTask){w->first, dir, filter, batch, count};
    if (!w->first) w->last = next;
    w->first = next;
}

static void pt_entries(PtWorker *w, PtItem **items, size_t count, int fd,
                       const PtFilter *filter) {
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
        // a changed kind too, since the path may have been replaced. A walk
        // tests a link that leads nowhere like a file. A snapshot returns it.
        unsigned char kind = w->pool->visit && p->error && !p->stat && !listed ? PT_FILE : p->kind;
        if (w->pool->accept && kind && kind != listed &&
            !w->pool->accept(w->pool->context,
                             (Bytes){(const uint8_t *)name, p->len - p->offset}, kind))
            continue;
        // A failed stat does not make a listed directory something else.
        bool directory = p->kind == PT_DIR || (!p->kind && listed == PT_DIR);
        // A rule that includes a dot name wins over the hidden default.
        bool hidden = name[0] == '.' && ((flags & PT_HIDE) || ((flags & PT_HIDE_DIRS) && directory));
        int verdict = pt_ignored(w, p, directory, filter);
        if (verdict == PT_IGNORED || (hidden && verdict != PT_INCLUDED)) continue;
        if (p->kind == PT_DIR) {
            // At a depth limit only a stat query needs to establish whether
            // a directory is empty. We can skip opening it otherwise.
            size_t limit = flags >> 16;
            bool mount = (flags & PT_ONE_FS) && p->stat->dev != w->pool->root->stat->dev;
            if (!mount && (!limit || (size_t)p->depth + 1 < limit || (flags & PT_STAT))) {
                p->index = w->count;
                pt_queue(w, p, filter, NULL, 0);
            }
        } else if ((flags & PT_READ) && p->kind == PT_FILE) pt_file(w, p, fd, name, follow);
        if (p->error && !w->failure) w->failure = p;
        // A fold only publishes entries with buffered output. Their path
        // and output both belong to the arena until all workers have joined.
        if (!w->pool->visit || p->bytes.len) w->items[w->count++] = p;
    }
}

// Order by component, so that "a/x" comes before "a-b". A slash sorts
// before every other byte, but after the end of a path.
static int pt_path_compare(const void *a, const void *b) {
    const PtItem *p = *(PtItem *const *)a, *q = *(PtItem *const *)b;
    size_t i = 0, n = p->len < q->len ? p->len : q->len;
    // Paths in a deep tree share long prefixes. Skip them a word at a time.
    while (n - i >= 8 && !memcmp(p->path + i, q->path + i, 8)) i += 8;
    while (p->path[i] && p->path[i] == q->path[i]) ++i;
    unsigned char left = (unsigned char)p->path[i], right = (unsigned char)q->path[i];
    if (left == '/' && right) return -1;
    if (right == '/' && left) return 1;
    return left - right;
}

// The entries of one directory differ only in their names. Put the last first.
static int pt_reverse_compare(const void *a, const void *b) {
    const PtItem *p = *(PtItem *const *)a, *q = *(PtItem *const *)b;
    return strcmp(q->path + q->offset, p->path + p->offset);
}

static PtItem **pt_first_name(const PtPool *pool, const PtItem *dir) {
    uintmax_t dev = dir->stat->dev, inode = dir->stat->inode;
    // Several devices can number their inodes from the same start.
    size_t i = (size_t)((inode ^ dev << 40) * UINT64_C(0x9E3779B97F4A7C15) >> 32) & pool->name_mask;
    for (; pool->names[i]; i = (i + 1) & pool->name_mask)
        if (pool->names[i]->stat->inode == inode && pool->names[i]->stat->dev == dev) break;
    return pool->names + i;
}

// Links can give a directory exponentially many names. A worker that is ahead
// of the others may find a later one first, so an earlier name still counts.
static bool pt_visited(PtPool *pool, PtItem *dir) {
    pthread_mutex_lock(&pool->lock);
    if (pool->name_count >= pool->name_mask / 2) {
        PtItem **old = pool->names;
        size_t size = old ? pool->name_mask + 1 : 0;
        pool->name_mask = size ? size * 2 - 1 : 255;
        pool->names = calloc(pool->name_mask + 1, sizeof *old);
        require(pool->names != NULL, "out of memory");
        for (size_t i = 0; i < size; ++i) if (old[i]) *pt_first_name(pool, old[i]) = old[i];
        free(old);
    }
    PtItem **first = pt_first_name(pool, dir);
    bool visited = *first && pt_path_compare(first, &dir) < 0;
    if (!*first) ++pool->name_count;
    else if (!visited && *first != dir) {
        (*first)->late = true;
        ++pool->relisted;
    }
    if (!visited) *first = dir;
    pthread_mutex_unlock(&pool->lock);
    return visited;
}

static void pt_visit(PtWorker *w, PtTask *job) {
    PtItem *parent = job->dir;
    if ((w->pool->policy & PT_VISIT_ONCE) && pt_visited(w->pool, parent)) return;
    int fd = pt_open_dir(w->pool, parent);
    if (job->batch) {
        pt_entries(w, job->batch, job->count, fd, job->filter);
        if (fd >= 0) close(fd);
        return;
    }
    if (fd < 0) {
        pt_unlisted(w, parent, errno);
        return;
    }
#if defined(SYS_getdents64) && defined(__GLIBC__) && defined(_GNU_SOURCE)
    enum { BUFFER_SIZE = 32768 };
    if (!w->listing) w->listing = pt_alloc(w, BUFFER_SIZE);
    size_t cursor = 0, extent = 0;
#else
    DIR *dir = fdopendir(fd);
    if (!dir) {
        pt_unlisted(w, parent, errno);
        close(fd);
        return;
    }
#endif
    size_t count = 0, flags = w->pool->flags;
    size_t limit = flags >> 16;
    PtControls controls = {0};
    // Skip dot names at no cost until a rule might include one.
    bool hide = (flags & PT_HIDE) && !pt_dots(job->filter);
    bool skipped = false, again = false;
    parent->empty = true;
list:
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
            if (!again) pt_filter_entry(&controls, flags, fd, name);
            if (hide) {
                skipped = true;
                continue;
            }
        } else if (again) continue;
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
    if (errno) pt_unlisted(w, parent, errno);
    if (!again) pt_filter_directory(w, job, fd, controls);
    if (skipped && !parent->error && pt_dots(job->filter)) {
        // This directory's own rules were not known when its dot names
        // went by. List it again for those.
#if defined(SYS_getdents64) && defined(__GLIBC__) && defined(_GNU_SOURCE)
        lseek(fd, 0, SEEK_SET);
#else
        rewinddir(dir);
#endif
        hide = skipped = false;
        again = true;
        goto list;
    }

    // The last task queued comes first.
    if ((w->pool->policy & PT_VISIT_ONCE) && count > 1)
        qsort(w->items, count, sizeof *w->items, pt_reverse_compare);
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
            pt_queue(w, parent, job->filter, batch + start, n < chunk ? n : chunk);
        }
    } else pt_entries(w, w->items, count, fd, job->filter);
#if defined(SYS_getdents64) && defined(__GLIBC__) && defined(_GNU_SOURCE)
    close(fd);
#else
    closedir(dir);
#endif
}

// A batch is sorted backwards, so its first entry is the last one.
static PtItem *const *pt_task_name(const PtTask *job) {
    return job->batch ? job->batch + job->count - 1 : (PtItem *const *)&job->dir;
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
        // Take the earliest names first. Otherwise a worker could list a whole
        // subtree under a later name before the others reach the first.
        PtTask **next = &pool->tasks;
        if (pool->policy & PT_VISIT_ONCE)
            while (*next && pt_path_compare(pt_task_name(*next), pt_task_name(w->first)) < 0)
                next = &(*next)->next;
        w->last->next = *next;
        *next = w->first;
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
        // When most links lead in circles, being ahead only wastes memory.
        if (pool->relisted > pool->name_count && pool->active) break;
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
        if (task->dir->error && !w->failure) w->failure = task->dir;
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
#ifdef _WIN32
    for (char *s = root->path; *s; ++s) if (*s == '\\') *s = '/';
    while (root->len > 1 && root->path[root->len - 1] == '/') root->path[--root->len] = 0;
#endif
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
        if (pool.rootfd < 0) pt_unlisted(team, root, errno);
        else {
            PtTask initial = {.dir = root};
            pt_filter_root(team, &initial, rules);
            pool.tasks = &initial;
            // Skip thread startup on small trees and single-directory chains.
            while (pool.tasks && (workers == 1 || !pool.tasks->next)) {
                PtTask *task = pool.tasks;
                pool.tasks = task->next;
                pt_visit(team, task);
                if (task->dir->error && !team->failure) team->failure = task->dir;
                pt_publish(team);
            }
            if (pool.tasks) {
                pthread_t threads[PT_MAX_WORKERS];
#ifdef SLOP_OUTPUT_GROUPS
                slop_begin_workers();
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
    PtItem *failure = root->error ? root : NULL, *unread = NULL;
    size_t total = 0;
    for (size_t i = 0; i < used; ++i) {
#ifdef SLOP_OUTPUT_GROUPS
        slop_account(&slop_written, team[i].written.bytes);
        if (team[i].written.overflow) slop_written.overflow = true;
#endif
        if (!failure) failure = team[i].failure;
        if (!unread) unread = team[i].unread;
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
    // The other failures in a snapshot are entries in the tree.
    if (!visit || !failure) failure = unread;
#ifdef SLOP_OUTPUT_GROUPS
    pt_record_walk(total, failure);
#endif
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
        *sum = failure ? SIZE_MAX : total;
        pt_free_tree(t);
        return NULL;
    }
    if (flags & PT_SORT) {
        size_t count = 0;
        for (size_t i = 0; i < t->count; ++i) {
            PtItem *p = t->items[i];
            // Drop what a worker found under a later name. The name itself
            // stays, as if no worker had tried to list it.
            if (p->parent->late) {
                // A link to "../x" can lead elsewhere under another mount. The
                // first name of this directory is gone then, and its entries
                // with it. One worker finds the names in order.
                if (workers > 1 && p->stat && *pt_first_name(&pool, p) == p) {
                    free(pool.names);
                    pt_free_tree(t);
                    return pt_walk_rules(path, flags, 1, max_size, context, visit, sum, separator,
                                         accept, enough, policy, rules);
                }
                continue;
            }
            if (p->late) {
                p->kind = PT_DIR;
                p->error = 0;
                p->empty = false;
            }
            p->index = count;
            t->items[count++] = p;
        }
        t->count = count;
    }
    free(pool.names);
    if (!pt_snapshots) require(!atexit(pt_release), "registering tree cleanup");
    t->next = pt_snapshots;
    return pt_snapshots = t;
}
#else
static inline size_t pt_identity(uintmax_t key) { return (size_t)key; }

// The compiler emits the whole imported module, even for programs that
// never walk a tree. Do not mistake an unsupported walk for an empty one.
static inline PathTree pt_walk_rules(Bytes path, size_t flags, size_t workers, size_t max_size,
                                     const void *context, PtVisit visit, size_t *sum, Bytes separator,
                                     PtAccept accept, PtAccept enough, size_t policy, const Bytes *rules) {
    (void)path; (void)flags; (void)workers; (void)max_size;
    (void)context; (void)visit; (void)sum; (void)separator;
    (void)accept; (void)enough; (void)policy; (void)rules;
    require(false, "directory traversal requires POSIX");
    return NULL;
}

#ifdef SLOP_OUTPUT_GROUPS
static inline Bytes sl_0N_file_walk_status(Words info) {
    (void)info;
    slop_fail_check("directory traversal requires POSIX");
}
#endif
#endif

static inline PathTree pt_walk(Bytes path, size_t flags, size_t workers, size_t max_size,
                               const void *context, PtVisit visit, size_t *sum, Bytes separator,
                               PtAccept accept) {
    return pt_walk_rules(path, flags, workers, max_size, context, visit, sum, separator,
                         accept, NULL, 0, NULL);
}

static inline PathTree sl_scan_tree_rules(Bytes root, size_t flags, size_t jobs, size_t max_size,
                                          size_t policy, Bytes rules) {
    if (flags & PT_READ) flags |= PT_STAT;
    if (policy & PT_VISIT_ONCE) flags |= PT_STAT | PT_SORT;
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
#ifdef _WIN32
#undef sysconf
#undef open
#undef fstat
#undef getcwd
#undef realpath
#undef flockfile
#undef funlockfile
#endif
#endif
