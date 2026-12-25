#ifndef SLOP_SHARING_H
#define SLOP_SHARING_H

// Copies made by run_copies can build one result together. heap_share opens
// the rest of the word heap and one map to the next run_copies. The copies
// take new words with heap_part and number new keys in the map with
// map_number, and each of them sees what the others add. When every copy has
// finished, all of it belongs to the caller. If any copy fails, the caller
// finds the heap and the map as they were.
//
// Only Linux can do this, with both the heap and the keys at addresses that
// all copies agree on. Everywhere else heap_share is false.
#ifdef SLOP_SHARING
#include <errno.h>
#include <sched.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>
#include "descriptors.h"
#ifndef MFD_NOEXEC_SEAL
#define MFD_NOEXEC_SEAL 0x0008U
#endif

// The memory is a file without a name. It holds the heap, then the keys and
// then the map's table, and takes up only the pages that something writes.
enum { SLOP_SHARE_SLOTS = 1 << 22, SLOP_SHARE_KEYS = SLOP_SHARE_SLOTS / 4 * 3 };
#define SLOP_SHARE_PAGE ((size_t)1 << 21)
#define SLOP_SHARE_HEAP ((SLOP_HEAP_WORDS * sizeof(SlWord) + SLOP_SHARE_PAGE - 1) / SLOP_SHARE_PAGE * SLOP_SHARE_PAGE)
#define SLOP_SHARE_BUSY UINT32_MAX

typedef struct {
    _Alignas(64) size_t heap; // Bytes in use from the start of the heap.
    _Alignas(64) size_t keys; // The same for the keys.
    _Alignas(64) size_t len;  // Keys in the map.
    _Alignas(64) SlMapEntry entries[SLOP_SHARE_KEYS];
    _Alignas(64) uint32_t slots[SLOP_SHARE_SLOTS]; // Entry number plus one.
} SlopShared;

static struct {
    SlopShared *table; // NULL unless something is open.
    int fd;
    WordMap map;
    struct SlWordMap before; // The map as heap_share found it.
    size_t heap, keys;       // Where the open parts start, in bytes.
    size_t keys_used;
} slop_share;

static inline bool slop_sharing(void) { return slop_share.table != NULL; }
static inline bool slop_is_shared(WordMap m) { return slop_sharing() && slop_share.map == m; }

static inline size_t slop_share_up(size_t n) { return (n + SLOP_SHARE_PAGE - 1) & ~(SLOP_SHARE_PAGE - 1); }

static void *slop_share_map(void *at, size_t size, int flags, int fd, size_t offset) {
    void *p = mmap(at, size, PROT_READ | PROT_WRITE, flags | MAP_NORESERVE, fd, (off_t)offset);
    // Large pages save most of the faults. Either call may fail without harm.
    if (p != MAP_FAILED) (void)madvise(p, size, MADV_HUGEPAGE);
    if (p != MAP_FAILED && flags & MAP_SHARED) (void)madvise(p, size, MADV_DONTDUMP);
    return p;
}

// Wait a little for another copy. Most waits are over in an instant.
static inline void slop_share_pause(unsigned *turn) {
    if (++*turn < 200) return;
    if (*turn < 400) { (void)sched_yield(); return; }
    struct timespec t = {0, 50000};
    (void)nanosleep(&t, NULL);
}

static inline bool sl_heap_share(WordHeap h, WordMap m, size_t at) {
    slop_parent_only();
    size_t heap = SLOP_HEAP_WORDS * sizeof(SlWord), from = at * sizeof(SlWord);
    require(at <= sl_heap_len(h) && from % SLOP_SHARE_PAGE == 0, "heap_share needs a multiple of 262144 words");
    require(!slop_share.table, "the heap is already open to copies");
    if (from == heap || m->len >= SLOP_SHARE_KEYS / 2 || m->owner != &slop_root_arena) return false;
    slop_open_keys();
    size_t size = SLOP_SHARE_HEAP + SLOP_KEY_SPACE + sizeof(SlopShared), keys = slop_share_up(slop_keys_used);
    if (keys >= SLOP_KEY_SPACE) return false;
    // Growing a file past this limit would end the program.
    struct rlimit most;
    if (getrlimit(RLIMIT_FSIZE, &most) || (most.rlim_cur != RLIM_INFINITY && most.rlim_cur < size)) return false;
    // Some systems insist on the second flag, and those before Linux 6.3 don't know it.
    int fd = memfd_create("slop", MFD_CLOEXEC | MFD_NOEXEC_SEAL);
    if (fd < 0 && errno == EINVAL) fd = memfd_create("slop", MFD_CLOEXEC);
    if (fd < 0 || (fd = slop_above_stdio(fd)) < 0) return false;
    SlopShared *table = ftruncate(fd, (off_t)size) ? MAP_FAILED
        : slop_share_map(NULL, sizeof *table, MAP_SHARED, fd, SLOP_SHARE_HEAP + SLOP_KEY_SPACE);
    if (table == MAP_FAILED) { close(fd); return false; }
    // Replacing part of a range that the program holds can only fail when the
    // system has no room for the bookkeeping. Then nothing has changed.
    if (slop_share_map((uint8_t *)SLOP_HEAP_BASE + from, heap - from, MAP_SHARED | MAP_FIXED, fd, from) == MAP_FAILED) {
        munmap(table, sizeof *table);
        close(fd);
        return false;
    }
    require(slop_share_map(slop_keys + keys, SLOP_KEY_SPACE - keys, MAP_SHARED | MAP_FIXED, fd, SLOP_SHARE_HEAP + keys)
            != MAP_FAILED, "out of memory");
    if (m->len) memcpy(table->entries, m->entries, m->len * sizeof *m->entries);
    for (size_t i = 0; i < m->len; ++i) {
        size_t slot = m->entries[i].hash & (SLOP_SHARE_SLOTS - 1);
        while (table->slots[slot]) slot = (slot + 1) & (SLOP_SHARE_SLOTS - 1);
        table->slots[slot] = (uint32_t)i + 1;
    }
    table->heap = from;
    table->keys = keys;
    table->len = m->len;
    slop_share.table = table;
    slop_share.fd = fd;
    slop_share.map = m;
    slop_share.before = *m;
    slop_share.heap = from;
    slop_share.keys = keys;
    slop_share.keys_used = slop_keys_used;
    slop_keys_end = slop_keys_used; // The next key takes a part of the shared range.
    // Until the copies are done, an index can be at most this. Words that no
    // copy has filled yet read as an empty key.
    m->entries = table->entries;
    m->slots = NULL;
    m->len = SLOP_SHARE_KEYS;
    m->cap = 0;
    return true;
}

// Take n more words and give the index of the first. With n = 0, this is where
// the parts end, which the caller needs when the copies are done.
static inline size_t sl_heap_part(WordHeap h, size_t n) {
    if (!n && !slop_share.table) return slop_share.heap / sizeof(SlWord);
    require(slop_share.table != NULL, "the heap is not open to copies");
    size_t heap = sl_heap_len(h) * sizeof(SlWord), size = n * sizeof(SlWord);
    require(n <= sl_heap_len(h), "word heap exhausted");
    size_t at = __atomic_load_n(&slop_share.table->heap, __ATOMIC_RELAXED);
    do require(size <= heap - at, "word heap exhausted");
    while (!__atomic_compare_exchange_n(&slop_share.table->heap, &at, at + size, false, __ATOMIC_RELAXED, __ATOMIC_RELAXED));
    return at / sizeof(SlWord);
}

// Each copy takes room for keys in parts of 64 KiB, or more for a long key. It
// starts without one, because the caller's own part would belong to every copy.
static void slop_share_enter(void) {
    if (slop_sharing()) slop_keys_end = slop_keys_used;
}
static void slop_more_keys(size_t size) {
    require(slop_share.table != NULL, "out of memory");
    size_t part = size > 65536 ? size : 65536;
    size_t at = __atomic_fetch_add(&slop_share.table->keys, part, __ATOMIC_RELAXED);
    require(at < SLOP_KEY_SPACE / 2 && part <= SLOP_KEY_SPACE / 2, "out of memory");
    slop_keys_used = at;
    slop_keys_end = at + part;
}

static size_t slop_share_number(WordMap m, Bytes key) {
    SlopShared *s = slop_share.table;
    size_t hash = slop_key_hash(key), slot = hash & (SLOP_SHARE_SLOTS - 1);
    for (unsigned turn = 0;;) {
        uint32_t at = __atomic_load_n(&s->slots[slot], __ATOMIC_ACQUIRE);
        if (at == SLOP_SHARE_BUSY) {
            slop_share_pause(&turn);
            continue;
        }
        if (!at) {
            if (!__atomic_compare_exchange_n(&s->slots[slot], &at, SLOP_SHARE_BUSY, false, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED))
                continue;
            // This copy alone fills the slot. A copy that dies here ends them all.
            size_t n = __atomic_fetch_add(&s->len, 1, __ATOMIC_RELAXED);
            require(n < SLOP_SHARE_KEYS, "too many keys in a map that copies share");
            m->entries[n] = (SlMapEntry){slop_number_key(key, n), hash, 0};
            __atomic_store_n(&s->slots[slot], (uint32_t)n + 1, __ATOMIC_RELEASE);
            return n + 1;
        }
        SlMapEntry *e = &m->entries[at - 1];
        if (e->hash == hash && equal(e->key, key)) return at;
        slot = (slot + 1) & (SLOP_SHARE_SLOTS - 1);
    }
}

// Make a range private again: what the copies added up to end, then zeros.
static void slop_share_keep(uint8_t *base, size_t from, size_t end, size_t size, size_t offset) {
    end = slop_share_up(end) < size ? slop_share_up(end) : size;
    if (end > from)
        require(slop_share_map(base + from, end - from, MAP_PRIVATE | MAP_FIXED, slop_share.fd, offset + from) != MAP_FAILED,
                "out of memory");
    if (size > end)
        require(slop_share_map(base + end, size - end, MAP_PRIVATE | MAP_FIXED | MAP_ANONYMOUS, -1, 0) != MAP_FAILED,
                "out of memory");
}

// run_copies calls this when no copy is left, and so does a program that ends
// before that. From here on the caller's memory is like any other, so later
// copies start with a private view of it.
static void slop_share_close(bool ok) {
    SlopShared *s = slop_share.table;
    if (!s) return;
    // Whatever goes wrong from here on ends the program, which calls this again.
    slop_share.table = NULL;
    WordMap m = slop_share.map;
    size_t len = s->len, cap = 16;
    *m = slop_share.before;
    if (ok) {
        while (cap - cap / 4 < len) cap *= 2;
        if (cap > m->cap) {
            SlMapEntry *entries = malloc((cap - cap / 4) * sizeof *entries);
            require(entries != NULL, "out of memory");
            free(m->entries);
            free(m->slots);
            m->entries = entries;
            m->slots = NULL;
            m->cap = cap;
        }
        memcpy(m->entries, s->entries, len * sizeof *m->entries);
        if (!m->slots) {
            m->slots = slop_zero_array(m->cap, sizeof *m->slots);
            m->len = 0;
        }
        // Every key is different, so an empty slot is all that each one needs.
        for (size_t i = m->len; i < len; ++i) {
            size_t slot = m->entries[i].hash & (m->cap - 1);
            while (m->slots[slot]) slot = (slot + 1) & (m->cap - 1);
            m->slots[slot] = i + 1;
        }
        m->len = len;
    }
    slop_keys_used = ok ? s->keys : slop_share.keys_used;
    slop_keys_end = SLOP_KEY_SPACE;
    slop_share_keep((uint8_t *)SLOP_HEAP_BASE, slop_share.heap, ok ? s->heap : slop_share.heap,
                    SLOP_HEAP_WORDS * sizeof(SlWord), 0);
    slop_share_keep(slop_keys, slop_share.keys, ok ? s->keys : slop_share.keys, SLOP_KEY_SPACE, SLOP_SHARE_HEAP);
    if (ok) slop_share.heap = s->heap;
    munmap(s, sizeof *s);
    // The heap and the keys keep the file alive. Nothing needs the table after them.
    if (ftruncate(slop_share.fd, SLOP_SHARE_HEAP + SLOP_KEY_SPACE)) { /* It only takes memory. */ }
    close(slop_share.fd);
}
#else
#ifdef SLOP_KEY_SPACE
static void slop_more_keys(size_t size) { (void)size; require(false, "out of memory"); }
#endif
static inline bool slop_sharing(void) { return false; }
static inline bool slop_is_shared(WordMap m) { (void)m; return false; }
static inline bool sl_heap_share(WordHeap h, WordMap m, size_t at) { (void)h; (void)m; (void)at; return false; }
static inline size_t sl_heap_part(WordHeap h, size_t n) {
    (void)h;
    require(!n, "the heap is not open to copies");
    return 0;
}
#endif

// These work the same with one copy or many, in shared words or private ones.
static inline SlWord *slop_heap_word(WordHeap h, size_t i) {
    require(i < sl_heap_len(h), "word index out of range");
    return &slop_heap_data(h)[i];
}

// Add n, wrapping around, and give the word as it was before.
static inline size_t sl_heap_add(WordHeap h, size_t i, size_t n) {
    return __atomic_fetch_add(&slop_heap_word(h, i)->value, n, __ATOMIC_ACQ_REL);
}

// Replace the word if it still equals old, and say whether it did.
static inline bool sl_heap_swap(WordHeap h, size_t i, size_t old, size_t value) {
    return __atomic_compare_exchange_n(&slop_heap_word(h, i)->value, &old, value, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
}

// Wait until the word is no longer old, for a tenth of a second at most, and
// give its value. The caller decides whether to go on waiting.
static inline size_t sl_heap_wait(WordHeap h, size_t i, size_t old) {
    SlWord *w = slop_heap_word(h, i);
    size_t now = __atomic_load_n(&w->value, __ATOMIC_ACQUIRE);
#ifdef SLOP_SHARING
    for (unsigned turn = 0; now == old && turn < 1400;) {
        slop_share_pause(&turn);
        now = __atomic_load_n(&w->value, __ATOMIC_ACQUIRE);
    }
#else
    (void)old; // No copy can change this word.
#endif
    return now;
}

#endif
