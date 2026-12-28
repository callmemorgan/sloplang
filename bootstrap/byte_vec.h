#ifndef SLOP_BYTE_VEC_H
#define SLOP_BYTE_VEC_H

// The compiler transfers ownership with slop_move_vec and emits a drop
// when a live owner leaves scope. Borrowed reads take a shallow copy.
typedef struct {
    uint8_t *data;
    size_t len, cap;
#ifdef SLOP_VEC_TRACE
    bool internal;
#endif
} ByteVec;
typedef Bytes ByteView;

static inline ByteVec sl_byte_vec(void) { return (ByteVec){0}; }

// Trace user-owned storage separately from standard-library temporaries.
static inline ByteVec slop_internal_vec(void) {
    ByteVec v = sl_byte_vec();
#ifdef SLOP_VEC_TRACE
    v.internal = true;
#endif
    return v;
}

static inline ByteVec slop_move_vec(ByteVec *source) {
    ByteVec moved = *source;
    *source = sl_byte_vec();
    return moved;
}

static inline void slop_drop_vec(ByteVec *v) {
    if (!v->data) return;
    free(v->data);
#ifdef SLOP_VEC_TRACE
    if (!v->internal) fputs("vec free\n", stderr);
#endif
    *v = sl_byte_vec();
}

static inline void slop_vec_reserve(ByteVec *v, size_t need) {
    if (need <= v->cap) return;
#ifdef SLOP_VEC_TRACE
    bool fresh = !v->data && !v->internal;
#endif
    size_t cap = v->cap;
    v->data = slop_grow_array(v->data, &cap, need, 1);
    v->cap = cap;
#ifdef SLOP_VEC_TRACE
    if (fresh) fputs("vec alloc\n", stderr);
#endif
}

static inline size_t sl_vec_len(ByteVec v) { return v.len; }
static inline void sl_vec_clear(ByteVec *v) { v->len = 0; }

static inline uint8_t slop_byte_pop(ByteVec *v) {
    require(v->len > 0, "pop from empty vector");
    return v->data[--v->len];
}

static inline void slop_byte_set(ByteVec *v, size_t i, uint8_t value) {
    require(i < v->len, "vector index out of range");
    v->data[i] = value;
}

static inline void sl_vec_push(ByteVec *v, uint8_t byte) {
    slop_vec_reserve(v, add(v->len, 1));
    v->data[v->len++] = byte;
}

static inline void sl_vec_extend(ByteVec *v, Bytes bytes) {
    if (!bytes.len) return;
    size_t end = add(v->len, bytes.len);
    slop_vec_reserve(v, end);
    memcpy(v->data + v->len, bytes.data, bytes.len);
    v->len = end;
}

// The checker keeps a view inside its owner's lifetime and excludes
// mutation during the loan. Only a copied snapshot can escape as Bytes.
static inline ByteView sl_vec_view(ByteVec v) {
    return (ByteView){v.data ? v.data : (const uint8_t *)"", v.len};
}

static inline void sl_print_view(ByteView view) { sl_print_bytes(view); }
static inline Bytes sl_view_bytes(ByteView view) {
#ifdef SLOP_OUTPUT_GROUPS
    if (slop_out.active) {
        uint8_t *data = slop_group_bytes(view.len);
        if (view.len) memcpy(data, view.data, view.len);
        return (Bytes){data, view.len};
    }
#endif
    return slop_copy_bytes(view.data, view.len);
}
static inline Bytes sl_vec_bytes(ByteVec v) { return sl_view_bytes(sl_vec_view(v)); }

#endif
