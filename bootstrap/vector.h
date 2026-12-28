#ifndef SLOP_VECTOR_H
#define SLOP_VECTOR_H

// The compiler fixes the element type. Only a vector of owners needs a
// cleanup function. It travels with storage through growth, moves and pop.
typedef struct {
    void *data;
    size_t len, cap;
    void (*drop_item)(void *, size_t);
} SlopVec;

typedef struct SlopView {
    const void *data;
    size_t len;
} SlopView;

// A writable loan of existing elements. It lasts for one call and never
// owns or grows the storage behind it.
typedef struct SlopSlice {
    void *data;
    size_t len;
} SlopSlice;

static inline SlopVec slop_vec_take(SlopVec *owner) {
    SlopVec moved = *owner;
    *owner = (SlopVec){0};
    return moved;
}

static inline void slop_vec_reset(SlopVec *owner) {
    if (owner->drop_item) {
        while (owner->len) {
            --owner->len;
            owner->drop_item(owner->data, owner->len);
        }
    } else owner->len = 0;
}

// Used only when the compiler knows the element type owns nothing.
static inline void slop_vec_reset_plain(SlopVec *owner) {
    owner->len = 0;
}

static inline void slop_vec_drop(SlopVec *owner) {
    if (!owner->data) return;
    slop_vec_reset(owner);
    free(owner->data);
    *owner = (SlopVec){0};
#ifdef SLOP_VEC_TRACE
    fputs("vec free\n", stderr);
#endif
}

// A Vec[u8] has the same byte width and growth limit as a ByteVec.
// Pass a separate descriptor so C never aliases the two struct types.
// The caller has excluded all loans of owner, including through bytes.
static inline void slop_vec_extend_bytes(SlopVec *owner, Bytes bytes) {
    ByteVec v = {.data = owner->data, .len = owner->len, .cap = owner->cap};
    sl_vec_extend(&v, bytes);
    owner->data = v.data;
    owner->len = v.len;
    owner->cap = v.cap;
}

static inline SlopView slop_vec_view(SlopVec owner) {
    return (SlopView){owner.data, owner.len};
}

// A nonempty subrange stays within the existing allocation. An empty
// range can start at the end of a vector whose data pointer is null.
static inline SlopView slop_vec_slice(SlopView view, size_t lo, size_t hi, size_t width) {
    require(lo <= hi && hi <= view.len, "vector slice out of range");
    if (lo == hi) return (SlopView){0};
    return (SlopView){(const unsigned char *)view.data + lo * width, hi - lo};
}

static inline SlopView slop_vec_slice_proven(SlopView view, size_t lo, size_t hi, size_t width) {
#ifdef SLOP_KEEP_CHECKS
    return slop_vec_slice(view, lo, hi, width);
#else
    if (lo == hi) return (SlopView){0};
    return (SlopView){(const unsigned char *)view.data + lo * width, hi - lo};
#endif
}

static inline SlopSlice slop_vec_loan(SlopVec owner) {
    return (SlopSlice){owner.data, owner.len};
}

static inline SlopSlice slop_byte_loan(ByteVec owner) {
    return (SlopSlice){owner.data, owner.len};
}

static inline SlopView slop_slice_view(SlopSlice slice) {
    return (SlopView){slice.data, slice.len};
}

static inline Bytes slop_view_bytes(SlopView view) {
#ifdef SLOP_WASM_STANDALONE
    // An empty slice keeps its address here too, as in slice().
    return (Bytes){view.data, view.len};
#else
    return (Bytes){view.len ? view.data : (const void *)"", view.len};
#endif
}

// The pointer of an empty slice can be null, and C does not define adding
// zero to it. A checked module keeps the plain sum. Its address zero is
// ordinary memory and the linked code stays easy to follow.
static inline SlopSlice slop_slice_range(SlopSlice slice, size_t lo, size_t hi, size_t width) {
    require(lo <= hi && hi <= slice.len, "vector slice out of range");
#ifndef SLOP_WASM_STANDALONE
    if (!slice.len) return slice;
#endif
    return (SlopSlice){(unsigned char *)slice.data + lo * width, hi - lo};
}

static inline void slop_drop_vector_item(void *data, size_t i) {
    slop_vec_drop(&((SlopVec *)data)[i]);
}

static inline void slop_drop_byte_item(void *data, size_t i) {
    slop_drop_vec(&((ByteVec *)data)[i]);
}

static inline void slop_vec_append(SlopVec *owner, const void *value, size_t width) {
    if (__builtin_expect(owner->len >= owner->cap, 0)) {
#ifdef SLOP_VEC_TRACE
        bool fresh = !owner->data;
#endif
        size_t cap = owner->cap;
        owner->data = slop_grow_array(owner->data, &cap, add(owner->len, 1), width);
        owner->cap = cap;
#ifdef SLOP_VEC_TRACE
        if (fresh) fputs("vec alloc\n", stderr);
#endif
    }
    memcpy((unsigned char *)owner->data + owner->len * width, value, width);
    owner->len++;
}

static inline size_t slop_vec_index(size_t len, size_t index) {
    require(index < len, "vector index out of range");
    return index;
}

static inline size_t slop_vec_pop_index(SlopVec *owner) {
    require(owner->len > 0, "pop from empty vector");
    return --owner->len;
}

static inline size_t slop_vec_pop_proven(SlopVec *owner) {
#ifdef SLOP_KEEP_CHECKS
    return slop_vec_pop_index(owner);
#else
    return --owner->len;
#endif
}

// Enter the helper only after all arguments have run. A bounds check in
// the left operand of a C assignment could precede the value expression.
static inline void slop_vec_replace(SlopVec *owner, size_t index, const void *value, size_t width) {
    size_t i = slop_vec_index(owner->len, index);
    if (owner->drop_item) owner->drop_item(owner->data, i);
    memcpy((unsigned char *)owner->data + i * width, value, width);
}

static inline void slop_vec_replace_plain(SlopVec *owner, size_t index, const void *value, size_t width) {
    size_t i = slop_vec_index(owner->len, index);
    memcpy((unsigned char *)owner->data + i * width, value, width);
}

static inline void slop_vec_replace_proven(SlopVec *owner, size_t index, const void *value, size_t width) {
#ifdef SLOP_KEEP_CHECKS
    slop_vec_replace(owner, index, value, width);
#else
    if (owner->drop_item) owner->drop_item(owner->data, index);
    memcpy((unsigned char *)owner->data + index * width, value, width);
#endif
}

static inline void slop_vec_replace_plain_proven(SlopVec *owner, size_t index, const void *value, size_t width) {
#ifdef SLOP_KEEP_CHECKS
    slop_vec_replace_plain(owner, index, value, width);
#else
    memcpy((unsigned char *)owner->data + index * width, value, width);
#endif
}

static inline void slop_slice_replace(SlopSlice slice, size_t index, const void *value, size_t width) {
    size_t i = slop_vec_index(slice.len, index);
    memcpy((unsigned char *)slice.data + i * width, value, width);
}

// Capture the element before growth can move storage. The compiler passes
// locals for vectors and their addresses for mutations. The comma operator
// makes each read a value, so callers cannot take the address of a slot.
#define SL_VEC_PUSH(T, ptr, value) \
    slop_vec_append((ptr), (T[]){(value)}, sizeof(T))
#define SL_VEC_SET(T, ptr, index, value) \
    slop_vec_replace((ptr), (index), (T[]){(value)}, sizeof(T))
#define SL_VEC_SET_PLAIN(T, ptr, index, value) \
    slop_vec_replace_plain((ptr), (index), (T[]){(value)}, sizeof(T))
#define SL_VEC_SET_PROVEN(T, ptr, index, value) \
    slop_vec_replace_proven((ptr), (index), (T[]){(value)}, sizeof(T))
#define SL_VEC_SET_PLAIN_PROVEN(T, ptr, index, value) \
    slop_vec_replace_plain_proven((ptr), (index), (T[]){(value)}, sizeof(T))
#define SL_SLICE_SET(T, slice, index, value) \
    slop_slice_replace((slice), (index), (T[]){(value)}, sizeof(T))
#define SL_VEC_AT(T, vector, index) \
    ((void)0, ((T const *)(vector).data)[slop_vec_index((vector).len, (index))])
// Only an exclusive, non-escaping receiver can use this lvalue.
#define SL_VEC_SLOT(T, vector, index) \
    (((T *)(vector).data)[slop_vec_index((vector).len, (index))])
#define SL_VEC_POP(T, ptr) \
    ((void)0, ((T const *)(ptr)->data)[slop_vec_pop_index(ptr)])
#ifdef SLOP_KEEP_CHECKS
#define SL_VEC_AT_PROVEN(T, vector, index) SL_VEC_AT(T, vector, index)
#define SL_VEC_POP_PROVEN(T, ptr) SL_VEC_POP(T, ptr)
#else
#define SL_VEC_AT_PROVEN(T, vector, index) \
    ((void)0, ((T const *)(vector).data)[(index)])
#define SL_VEC_POP_PROVEN(T, ptr) \
    ((void)0, ((T const *)(ptr)->data)[slop_vec_pop_proven(ptr)])
#endif

#endif
