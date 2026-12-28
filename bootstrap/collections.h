#ifndef SLOP_COLLECTIONS_H
#define SLOP_COLLECTIONS_H

// Include after runtime.h. The program thread owns a chain of arenas.
// The compiler prevents references from escaping their scratch scopes.
typedef struct SlBuffer {
    struct SlBuffer *next;
    size_t len, cap;
    uint8_t *data;
} *Buffer;

// Through this type a compiler can tell that writing a word leaves the
// length and address of the vector alone, so it need not load them again.
typedef struct {
    size_t value;
} SlWord;
_Static_assert(sizeof(SlWord) == sizeof(size_t) && _Alignof(SlWord) == _Alignof(size_t), "a word has no padding");

typedef struct SlWords {
    struct SlWords *next;
    size_t len, cap;
    size_t *data;
} *Words;

// A program has at most one word heap, and its length never changes.
typedef struct SlWordHeap {
    size_t len;
    SlWord *data;
} *WordHeap;

// Build with SLOP_HEAP_WORDS set to the length that the program asks for, and
// 64-bit Linux keeps the heap at an address known in advance. Then an access
// loads neither the address nor the length. The heap starts below the usual
// address of a program without PIE, so only a PIE can do this. Address
// Sanitizer keeps its own data there.
#if defined(__has_feature)
#if __has_feature(address_sanitizer)
#define SLOP_HEAP_SANITIZED
#endif
#elif defined(__SANITIZE_ADDRESS__)
#define SLOP_HEAP_SANITIZED
#endif
#if defined(SLOP_HEAP_WORDS) && defined(__linux__) && defined(__LP64__) && defined(__PIE__) && defined(_GNU_SOURCE) \
    && !defined(SLOP_HEAP_SANITIZED)
#include <sys/mman.h>
#define SLOP_HEAP_BASE ((uintptr_t)1 << 21)
#ifndef MAP_FIXED_NOREPLACE
#define MAP_FIXED_NOREPLACE 0x100000
#endif
_Static_assert(SLOP_HEAP_WORDS > 0 && SLOP_HEAP_WORDS <= PTRDIFF_MAX / sizeof(SlWord), "SLOP_HEAP_WORDS is out of range");
#endif

// slop_number_key explains the first of these, and sharing.h the second.
#if defined(SLOP_NUMBERED_KEYS) && defined(__linux__) && defined(__LP64__) && defined(_GNU_SOURCE)
#include <sys/mman.h>
#define SLOP_KEY_SPACE ((size_t)1 << 36)
// Cross headers can define MFD_CLOEXEC even when the selected glibc
// predates the memfd_create wrapper. Keep the ordinary private heap.
#ifdef __GLIBC_PREREQ
#define SLOP_HAVE_MEMFD_CREATE __GLIBC_PREREQ(2, 27)
#else
#define SLOP_HAVE_MEMFD_CREATE 1
#endif
#if defined(SLOP_HEAP_BASE) && defined(MFD_CLOEXEC) && SLOP_HAVE_MEMFD_CREATE
#define SLOP_SHARING
static void slop_share_close(bool ok);
#endif
#endif

typedef struct {
    Bytes key;
    size_t hash, value;
} SlMapEntry;

typedef struct SlWordMap {
    struct SlWordMap *next;
    struct SlopArena *owner;
    size_t len, cap;
    SlMapEntry *entries;  // Dense, in insertion order.
    size_t *slots;        // Entry index plus one, zero for an empty slot.
} *WordMap;

typedef struct SlByteBlock {
    struct SlByteBlock *next;
    size_t used, cap;
    uint8_t bytes[];
} SlByteBlock;

typedef struct {
    uint8_t *data;
    size_t len;
} SlopText;

typedef struct SlopStrings {
    struct SlopStrings *next;
    size_t cap;
    SlopText *slots;
} *Strings;

// File reads can own malloc storage or mapped pages. Their release operation
// lives in system.h so pure collection users need no POSIX dependencies.
typedef struct SlopExternalBytes {
    struct SlopExternalBytes *next;
    uint8_t *data;
    size_t size;
    void (*release)(uint8_t *, size_t);
} SlopExternalBytes;

typedef struct SlopArena {
    struct SlopArena *parent, *child;
    Buffer buffers;
    Words vectors;
    WordMap maps;
    Strings strings;
    SlByteBlock *blocks, *small;
    SlopExternalBytes *external;
} SlopArena;

static SlopArena slop_root_arena;
static SlopArena *slop_current_arena = &slop_root_arena;

static inline void slop_clear_arena(SlopArena *a, bool reuse) {
    while (a->buffers) {
        Buffer b = a->buffers;
        a->buffers = b->next;
        free(b->data);
        free(b);
    }
    while (a->vectors) {
        Words v = a->vectors;
        a->vectors = v->next;
        free(v->data);
        free(v);
    }
    while (a->maps) {
        WordMap m = a->maps;
        a->maps = m->next;
        free(m->slots);
        free(m->entries);
        free(m);
    }
    while (a->strings) {
        Strings t = a->strings;
        a->strings = t->next;
        for (size_t i = 0; i < t->cap; ++i) free(t->slots[i].data);
        free(t->slots);
        free(t);
    }
    while (a->external) {
        SlopExternalBytes *item = a->external;
        a->external = item->next;
        item->release(item->data, item->size);
        free(item);
    }
    // Reuse at most one small byte block at this depth, never a large read.
    SlByteBlock *keep = reuse ? a->small : NULL;
    while (a->blocks) {
        SlByteBlock *b = a->blocks;
        a->blocks = b->next;
        if (b != keep) free(b);
    }
    if (keep) {
        keep->used = 0;
        keep->next = NULL;
    }
    a->blocks = a->small = keep;
}

static void slop_free_collections(void) {
#ifdef SLOP_SHARING
    slop_share_close(false);
#endif
    // Heap frames remain valid even if a fatal check exits inside scratch.
    SlopArena *a = &slop_root_arena;
    while (a->child) a = a->child;
    while (a) {
        SlopArena *parent = a->parent;
        slop_clear_arena(a, false);
        if (parent) free(a);
        a = parent;
    }
    slop_root_arena.child = NULL;
    slop_current_arena = &slop_root_arena;
}

static inline void slop_init_collections(void) {
    static bool initialized;
    if (!initialized) {
        require(atexit(slop_free_collections) == 0, "cannot register collection cleanup");
        initialized = true;
    }
}

static inline void *slop_zero_array(size_t count, size_t width) {
    require(count <= PTRDIFF_MAX / width, "collection too large");
    void *p = calloc(count, width);
    require(p != NULL, "out of memory");
    return p;
}

static inline void slop_scratch_enter(void) {
    SlopArena *a = slop_current_arena;
    if (!a->child) {
        slop_init_collections();
        a->child = slop_zero_array(1, sizeof *a->child);
        a->child->parent = a;
    }
    slop_current_arena = a->child;
#ifdef SLOP_SCRATCH_TRACE
    fputs("scratch enter\n", stderr);
#endif
}

static inline void slop_scratch_leave(void) {
    SlopArena *a = slop_current_arena;
    require(a->parent != NULL, "unbalanced scratch scope");
    slop_clear_arena(a, true);
    slop_current_arena = a->parent;
#ifdef SLOP_SCRATCH_TRACE
    fputs("scratch leave\n", stderr);
#endif
}

// Reallocation is reserved for private arrays. No Bytes value can point into
// them. If realloc fails the previous allocation still belongs to the handle.
// Pass a local copy of the capacity so Clang can keep the owner in registers.
#if defined(__GNUC__) || defined(__clang__)
__attribute__((noinline, cold))
#endif
static void *slop_grow_array(void *data, size_t *cap, size_t need, size_t width) {
    size_t n = *cap ? *cap : 16;
    if (n < need && n <= PTRDIFF_MAX / width / 2) n *= 2;
    if (n < need) n = need;
    require(n <= PTRDIFF_MAX / width, "collection too large");
    void *p = realloc(data, n * width);
    require(p != NULL, "out of memory");
    *cap = n;
    return p;
}

// Pool small immutable strings, giving large payloads their own block. The
// caller fills a fresh region once, then publishes it as read-only Bytes.
static inline uint8_t *slop_alloc_bytes_in(SlopArena *arena, size_t n) {
    static uint8_t empty;
    if (!n) return &empty;
    SlByteBlock *b = arena->small;
    if (!b || n > b->cap - b->used) {
        slop_init_collections();
        size_t cap = n > 4096 ? n : 16384;
        require(cap <= PTRDIFF_MAX - sizeof *b, "byte allocation too large");
        b = malloc(sizeof *b + cap);
        require(b != NULL, "out of memory");
        b->next = arena->blocks;
        b->used = 0;
        b->cap = cap;
        arena->blocks = b;
        if (n <= 4096) arena->small = b;
    }
    uint8_t *result = b->bytes + b->used;
    b->used += n;
    return result;
}

static inline uint8_t *slop_alloc_bytes(size_t n) {
    return slop_alloc_bytes_in(slop_current_arena, n);
}

static inline Bytes slop_copy_bytes_in(SlopArena *arena, const uint8_t *data, size_t n) {
    uint8_t *copy = slop_alloc_bytes_in(arena, n);
    if (n) memcpy(copy, data, n);
    return (Bytes){copy, n};
}

static inline Bytes slop_copy_bytes(const uint8_t *data, size_t n) {
    return slop_copy_bytes_in(slop_current_arena, data, n);
}

static inline Buffer slop_buffer_in(SlopArena *arena) {
    slop_init_collections();
    Buffer b = slop_zero_array(1, sizeof *b);
    b->next = arena->buffers;
    arena->buffers = b;
    return b;
}

static inline Buffer sl_buffer(void) { return slop_buffer_in(slop_current_arena); }

static inline void slop_grow_buffer(Buffer b, size_t need) {
    size_t cap = b->cap;
    b->data = slop_grow_array(b->data, &cap, need, 1);
    b->cap = cap;
}

static inline void sl_buf_push(Buffer b, uint8_t c) {
    if (b->len == b->cap) slop_grow_buffer(b, add(b->len, 1));
    b->data[b->len++] = c;
}

static inline void sl_buf_truncate(Buffer b, size_t n) {
    require(n <= b->len, "cannot grow by truncating");
    b->len = n;
}

static inline void sl_buf_append(Buffer b, Bytes text) {
    if (!text.len) return;
    size_t end = add(b->len, text.len);
    if (end > b->cap) slop_grow_buffer(b, end);
    memcpy(b->data + b->len, text.data, text.len);
    b->len = end;
}

static inline void sl_buf_clear(Buffer b) { b->len = 0; }
static inline size_t sl_buf_size(Buffer b) { return b->len; }
static inline Bytes sl_buf_bytes(Buffer b) { return slop_copy_bytes(b->data, b->len); }

// Transfer storage to the current arena. The original handle becomes empty,
// even if its own lifetime extends past this scratch scope.
static inline Bytes sl_buf_take_bytes(Buffer b) {
    if (!b->len) return (Bytes){(const uint8_t *)"", 0};
    Buffer frozen = sl_buffer();
    frozen->data = b->data;
    frozen->len = b->len;
    frozen->cap = b->cap;
    b->data = NULL;
    b->len = b->cap = 0;
    return (Bytes){frozen->data, frozen->len};
}

static inline void sl_buf_write(Buffer b) {
    if (b->len) sl_print_bytes((Bytes){b->data, b->len});
}

static inline Words sl_words(size_t n) {
    slop_init_collections();
    Words v = slop_zero_array(1, sizeof *v);
    v->next = slop_current_arena->vectors;
    slop_current_arena->vectors = v;
    if (n) v->data = slop_zero_array(n, sizeof *v->data);
    v->cap = v->len = n;
    return v;
}

static inline size_t sl_word_len(Words v) { return v->len; }
static inline size_t sl_word_get(Words v, size_t i) {
    require(i < v->len, "word index out of range");
    return ((SlWord *)v->data)[i].value;
}

static inline void sl_word_set(Words v, size_t i, size_t value) {
    require(i < v->len, "word index out of range");
    ((SlWord *)v->data)[i].value = value;
}

static inline void slop_grow_words(Words v, size_t need) {
    size_t cap = v->cap;
    v->data = slop_grow_array(v->data, &cap, need, sizeof *v->data);
    v->cap = cap;
}

static inline void sl_word_push(Words v, size_t value) {
    if (v->len == v->cap) slop_grow_words(v, add(v->len, 1));
    v->data[v->len++] = value;
}

static inline size_t sl_word_pop(Words v) {
    require(v->len > 0, "pop from empty vector");
    return v->data[--v->len];
}

static inline void sl_word_truncate(Words v, size_t n) {
    require(n <= v->len, "cannot grow by truncating");
    v->len = n;
}

static inline WordHeap sl_word_heap(size_t n) {
    static struct SlWordHeap heap;
    static bool made;
    require(!made, "a program can have only one word heap");
    made = true;
#ifdef SLOP_HEAP_BASE
    require(n == SLOP_HEAP_WORDS, "the word heap differs from SLOP_HEAP_WORDS");
    // The system supplies zeroed pages when they are first used. An older
    // kernel ignores the flag and may choose another address.
    void *base = (void *)SLOP_HEAP_BASE;
    void *p = mmap(base, n * sizeof(SlWord), PROT_READ | PROT_WRITE,
                   MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE | MAP_FIXED_NOREPLACE, -1, 0);
    require(p == base, "cannot reserve the word heap");
    heap.data = p;
#else
    heap.data = slop_zero_array(n ? n : 1, sizeof *heap.data);
#endif
    heap.len = n;
    return &heap;
}

#ifdef SLOP_HEAP_BASE
static inline size_t sl_heap_len(WordHeap h) { (void)h; return SLOP_HEAP_WORDS; }
static inline SlWord *slop_heap_data(WordHeap h) { (void)h; return (SlWord *)SLOP_HEAP_BASE; }
#else
static inline size_t sl_heap_len(WordHeap h) { return h->len; }
static inline SlWord *slop_heap_data(WordHeap h) { return h->data; }
#endif

static inline size_t sl_heap_get(WordHeap h, size_t i) {
    require(i < sl_heap_len(h), "word index out of range");
    return slop_heap_data(h)[i].value;
}

static inline void sl_heap_set(WordHeap h, size_t i, size_t value) {
    require(i < sl_heap_len(h), "word index out of range");
    slop_heap_data(h)[i].value = value;
}

// Indexed strings own replaceable copies. Only a snapshot in the caller's
// current arena can escape a lookup, never a pointer to a mutable slot.
static inline Strings sl_strings(void) {
    slop_init_collections();
    Strings t = slop_zero_array(1, sizeof *t);
    t->next = slop_current_arena->strings;
    slop_current_arena->strings = t;
    return t;
}

static inline void sl_text_set(Strings t, size_t index, Bytes text) {
    require(text.len <= PTRDIFF_MAX, "text too large");
    if (index >= t->cap) {
        // Missing slots already read as empty, including at SIZE_MAX.
        if (!text.len) return;
        size_t cap = t->cap;
        t->slots = slop_grow_array(t->slots, &cap, add(index, 1), sizeof *t->slots);
        for (size_t i = t->cap; i < cap; ++i) t->slots[i] = (SlopText){0};
        t->cap = cap;
    }
    SlopText *slot = &t->slots[index];
    if (!text.len) {
        free(slot->data);
        *slot = (SlopText){0};
        return;
    }
    if (slot->len != text.len) {
        uint8_t *p = realloc(slot->data, text.len);
        require(p != NULL, "out of memory");
        slot->data = p;
        slot->len = text.len;
    }
    memcpy(slot->data, text.data, text.len);
}

static inline size_t sl_text_length(Strings t, size_t index) {
    return index < t->cap ? t->slots[index].len : 0;
}

static inline Bytes sl_text_get(Strings t, size_t index) {
    size_t len = sl_text_length(t, index);
    if (!len) return (Bytes){(const uint8_t *)"", 0};
    return slop_copy_bytes(t->slots[index].data, len);
}

static inline void sl_text_append(Buffer dest, Strings t, size_t index) {
    size_t len = sl_text_length(t, index);
    if (len) sl_buf_append(dest, (Bytes){t->slots[index].data, len});
}

static inline WordMap slop_word_map_in(SlopArena *owner) {
    slop_init_collections();
    WordMap m = slop_zero_array(1, sizeof *m);
    m->owner = owner;
    m->next = owner->maps;
    owner->maps = m;
    return m;
}

static inline WordMap sl_word_map(void) { return slop_word_map_in(slop_current_arena); }

// With SLOP_NUMBERED_KEYS, a map that lasts until the program ends stores the
// number of each entry just before its key. Looking up a key that came out of
// the map then takes no hash. These keys share one range of addresses, so any
// other text is recognized as such. The range takes memory only as it fills.
#ifdef SLOP_KEY_SPACE
static uint8_t *slop_keys;
static size_t slop_keys_used, slop_keys_end = SLOP_KEY_SPACE;

static void slop_more_keys(size_t size); // in sharing.h

// A saved heap needs its texts where they were, so its build defines an address
// for them in SLOP_KEY_BASE. If something else is there, nothing can be saved.
static void slop_open_keys(void) {
    if (slop_keys) return;
    const int flags = MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE;
    void *p = MAP_FAILED;
#ifdef SLOP_KEY_BASE
    void *base = (void *)SLOP_KEY_BASE;
    p = mmap(base, SLOP_KEY_SPACE, PROT_READ | PROT_WRITE, flags | MAP_FIXED_NOREPLACE, -1, 0);
    if (p != MAP_FAILED && p != base) {
        munmap(p, SLOP_KEY_SPACE);
        p = MAP_FAILED;
    }
#endif
    if (p == MAP_FAILED) p = mmap(NULL, SLOP_KEY_SPACE, PROT_READ | PROT_WRITE, flags, -1, 0);
    require(p != MAP_FAILED, "out of memory");
    slop_keys = p;
}

static Bytes slop_number_key(Bytes key, size_t number) {
    slop_open_keys();
    require(key.len <= SLOP_KEY_SPACE / 2, "out of memory");
    size_t size = sizeof number + ((key.len + 7) & ~(size_t)7);
    if (size > slop_keys_end - slop_keys_used) slop_more_keys(size);
    uint8_t *p = slop_keys + slop_keys_used;
    slop_keys_used += size;
    memcpy(p, &number, sizeof number);
    if (key.len) memcpy(p + sizeof number, key.data, key.len);
    return (Bytes){p + sizeof number, key.len};
}

// The entry whose own key this is, counted from one. Part of a key can follow
// bytes that look like a number, so the entry must have this very address.
static inline size_t slop_numbered_entry(WordMap m, Bytes key) {
    size_t at = (uintptr_t)key.data - (uintptr_t)slop_keys, number;
    if (!slop_keys || at - sizeof number >= SLOP_KEY_SPACE - sizeof number || at % 8) return 0;
    memcpy(&number, slop_keys + at - sizeof number, sizeof number);
    if (number >= m->len) return 0;
    Bytes found = m->entries[number].key;
    return found.data == key.data && found.len == key.len ? number + 1 : 0;
}
#endif

static inline size_t slop_key_hash(Bytes key) {
    // Hash words without unaligned loads or reading beyond the slice.
    // Wrapping is intentional. A match always checks the actual key bytes.
    const uint64_t mix = UINT64_C(0x9e3779b97f4a7c15);
    const uint8_t *p = key.data;
    size_t n = key.len;
    uint64_t h = mix ^ n;
    while (n > 8) {
        uint64_t word;
        memcpy(&word, p, 8);
        h = (h ^ word) * mix;
        h ^= h >> 32;
        p += 8;
        n -= 8;
    }
    if (n >= 4) {
        // Overlapping ends cover all four to eight remaining bytes.
        uint32_t first, last;
        memcpy(&first, p, 4);
        memcpy(&last, p + (n - 4), 4);
        h ^= ((uint64_t)first << 32) | last;
    } else if (n) {
        h ^= p[0] | ((uint64_t)p[n / 2] << 8) | ((uint64_t)p[n - 1] << 16);
    }
    h = (h ^ (h >> 29)) * mix;
    return (size_t)(h ^ (h >> 32));
}

// The table is a power of two and at most 3/4 full, so every probe stops.
static inline size_t slop_map_probe(WordMap m, Bytes key, size_t hash) {
    size_t slot = hash & (m->cap - 1);
    while (m->slots[slot]) {
        SlMapEntry *entry = &m->entries[m->slots[slot] - 1];
        if (entry->hash == hash && equal(entry->key, key)) break;
        slot = (slot + 1) & (m->cap - 1);
    }
    return slot;
}

static inline void slop_map_grow(WordMap m) {
    size_t cap = m->cap ? add(m->cap, m->cap) : 16;
    size_t count = cap - cap / 4;
    require(count <= PTRDIFF_MAX / sizeof *m->entries, "map too large");
    SlMapEntry *entries = realloc(m->entries, count * sizeof *entries);
    require(entries != NULL, "out of memory");
    m->entries = entries;
    size_t *slots = slop_zero_array(cap, sizeof *slots);
    free(m->slots);
    m->slots = slots;
    m->cap = cap;
    for (size_t i = 0; i < m->len; ++i)
        slots[slop_map_probe(m, entries[i].key, entries[i].hash)] = i + 1;
}

#include "sharing.h"

static inline size_t sl_map_len(WordMap m) {
    require(!slop_is_shared(m), "copies can only number the keys of a map that they share");
    return m->len;
}
static inline size_t slop_map_index(WordMap m, Bytes key) {
    require(!slop_is_shared(m), "copies can only number the keys of a map that they share");
#ifdef SLOP_KEY_SPACE
    size_t numbered = slop_numbered_entry(m, key);
    if (numbered) return numbered;
#endif
    return m->len ? m->slots[slop_map_probe(m, key, slop_key_hash(key))] : 0;
}

static inline size_t sl_map_get(WordMap m, Bytes key) {
    size_t index = slop_map_index(m, key);
    return index ? m->entries[index - 1].value : 0;
}

static inline bool sl_map_has(WordMap m, Bytes key) {
    return slop_map_index(m, key) != 0;
}

// The number of a key, counted from one. A new key gets the next number.
static inline size_t slop_map_entry(WordMap m, Bytes key) {
    size_t hash = slop_key_hash(key);
    if (!m->cap) slop_map_grow(m);
    size_t slot = slop_map_probe(m, key, hash);
    if (m->slots[slot]) {
        return m->slots[slot];
    }
    if (m->len == m->cap - m->cap / 4) {
        slop_map_grow(m);
        slot = slop_map_probe(m, key, hash);
    }
    // A key copied to an older map must outlive the inserting scope. While copies
    // share one map, only its own keys go to the range that a failure empties.
#ifdef SLOP_KEY_SPACE
    Bytes saved = m->owner == &slop_root_arena && !slop_sharing() ? slop_number_key(key, m->len) : slop_copy_bytes_in(m->owner, key.data, key.len);
#else
    Bytes saved = slop_copy_bytes_in(m->owner, key.data, key.len);
#endif
    m->entries[m->len] = (SlMapEntry){saved, hash, 0};
    return m->slots[slot] = ++m->len;
}

static inline size_t *slop_map_slot(WordMap m, Bytes key) {
    require(!slop_is_shared(m), "copies can only number the keys of a map that they share");
    size_t number = slop_map_entry(m, key); // This can move the entries.
    return &m->entries[number - 1].value;
}

static inline size_t sl_map_number(WordMap m, Bytes key) {
#ifdef SLOP_KEY_SPACE
    size_t numbered = slop_numbered_entry(m, key);
    if (numbered) return numbered;
#endif
#ifdef SLOP_SHARING
    if (slop_is_shared(m)) return slop_share_number(m, key);
#endif
    return slop_map_entry(m, key);
}

static inline void sl_map_put(WordMap m, Bytes key, size_t value) {
    *slop_map_slot(m, key) = value;
}

static inline void sl_map_add(WordMap m, Bytes key, size_t delta) {
    size_t *slot = slop_map_slot(m, key);
    *slot = add(*slot, delta);
}

static inline Bytes sl_map_key(WordMap m, size_t i) {
    require(i < m->len, "map index out of range");
    return m->entries[i].key;
}

#endif
