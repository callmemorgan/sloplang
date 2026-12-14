// Per-compilation storage. Bytes borrow the source buffer or static literals.
// Nodes and child links use indices, which stay valid across reallocations.
typedef struct {
    Bytes tag, type;
    size_t start, end, first, count;
    // At most 512 after validation, or 513 while checking the next parent.
    unsigned height;
    enum { UNCHECKED_CALL, EXPLICIT_ARGS, IMPLICIT_SELF } receiver;
} SyntaxNode;

typedef struct { Bytes name, result; size_t first, count; bool has_self; } Signature;
typedef struct { Bytes name, type; bool writable; } Local;

#define ARRAY(T) struct { T *data; size_t len, cap; }
typedef struct {
    Bytes source;
    bool compiler_mode;
    ARRAY(SyntaxNode) nodes;
    ARRAY(size_t) children;
    ARRAY(size_t) stack;
    ARRAY(Signature) signatures;
    ARRAY(Bytes) parameters;
    ARRAY(Local) locals;
    ARRAY(uint8_t) output;
} Compiler;
#undef ARRAY

static void *grow_buffer(void *ptr, size_t *cap, size_t width, size_t need) {
    size_t n = *cap ? *cap : 32;
    while (n < need) n = add(n, n);
    require(n <= SIZE_MAX / width, "buffer too large");
    void *grown = realloc(ptr, n * width);
    require(grown != NULL, "out of memory");
    *cap = n;
    return grown;
}

#define RESERVE(a, need) do { \
    if ((need) > (a).cap) \
        (a).data = grow_buffer((a).data, &(a).cap, sizeof *(a).data, (need)); \
} while (0)
#define PUSH(a, value) do { \
    RESERVE(a, add((a).len, 1)); \
    (a).data[(a).len++] = (value); \
} while (0)

static const Bytes missing = {(const uint8_t *)"", 0};

static void store_node(void *context, Bytes tag, size_t start, size_t end, size_t count) {
    Compiler *c = context;
    size_t base = sub(c->stack.len, count);
    SyntaxNode node = {tag, missing, start, end, c->children.len, count, 1, UNCHECKED_CALL};
    for (size_t i = base; i < c->stack.len; ++i) {
        size_t id = c->stack.data[i];
        PUSH(c->children, id);
        unsigned height = c->nodes.data[id].height + 1;
        if (height > node.height) node.height = height;
    }
    // Long left-associative chains can build deep trees without recursive parsing.
    if (node.height > 512)
        diagnostic("limit", start, end, (Diagnostic){.message = diagnostic_text("tree depth")});
    c->stack.len = base;
    PUSH(c->nodes, node);
    PUSH(c->stack, c->nodes.len - 1);
}

static const SyntaxNode *get_node(const Compiler *c, size_t n) {
    require(n < c->nodes.len, "node index out of range");
    return &c->nodes.data[n];
}

static bool sl_compiler_mode(const Compiler *c) { return c->compiler_mode; }
static size_t sl_root(const Compiler *c) {
    require(c->stack.len == 1, "missing tree root");
    return c->stack.data[0];
}
static Bytes sl_tag(const Compiler *c, size_t n) { return get_node(c, n)->tag; }
static Bytes sl_text(const Compiler *c, size_t n) {
    const SyntaxNode *node = get_node(c, n);
    return slice(c->source, node->start, node->end);
}
static size_t sl_arity(const Compiler *c, size_t n) { return get_node(c, n)->count; }
static size_t sl_child(const Compiler *c, size_t n, size_t i) {
    const SyntaxNode *node = get_node(c, n);
    require(i < node->count, "child index out of range");
    return c->children.data[node->first + i];
}
static void sl_note(Compiler *c, size_t n, Bytes type) {
    require(n < c->nodes.len, "node index out of range");
    c->nodes.data[n].type = type;
}
static Bytes sl_type_of(const Compiler *c, size_t n) { return get_node(c, n)->type; }
// Slop checks argument modes and types. Keep its decision on the call node
// so the emitter cannot accidentally treat an unchecked call as a full one.
static inline void sl_set_receiver(Compiler *c, size_t n, bool implicit) {
    require(get_node(c, n)->receiver == UNCHECKED_CALL, "call already checked");
    c->nodes.data[n].receiver = implicit ? IMPLICIT_SELF : EXPLICIT_ARGS;
}
static inline bool sl_uses_receiver(const Compiler *c, size_t n) {
    const SyntaxNode *node = get_node(c, n);
    require(node->receiver != UNCHECKED_CALL, "unchecked call");
    return node->receiver == IMPLICIT_SELF;
}
static void sl_error_at(Compiler *c, size_t n, Bytes message) {
    const SyntaxNode *node = get_node(c, n);
    diagnostic("compile", node->start, node->end, (Diagnostic){.message = message});
}
static inline void sl_problem(Compiler *c, size_t n, Bytes code, Bytes message, Bytes expected,
                              Bytes actual, Bytes callee, size_t argument) {
    const SyntaxNode *node = get_node(c, n);
    Diagnostic d = {.code = code, .message = message, .expected = expected,
                    .actual = actual, .callee = callee, .argument = argument};
    if (equal(code, diagnostic_text("missing_case"))) d.missing = expected;
    if (equal(code, diagnostic_text("receiver_type"))) d.receiver = diagnostic_text("self");
    diagnostic("compile", node->start, node->end, d);
}

static void sl_declare(Compiler *c, Bytes name, Bytes result, bool has_self) {
    Signature f = {name, result, c->parameters.len, 0, has_self};
    PUSH(c->signatures, f);
}
static void sl_parameter(Compiler *c, Bytes type) {
    require(c->signatures.len != 0, "no signature for parameter");
    PUSH(c->parameters, type);
    ++c->signatures.data[c->signatures.len - 1].count;
}
static const Signature *find_signature(const Compiler *c, Bytes name) {
    for (size_t i = 0; i < c->signatures.len; ++i)
        if (equal(c->signatures.data[i].name, name)) return &c->signatures.data[i];
    return NULL;
}
static Bytes sl_result_type(const Compiler *c, Bytes name) {
    const Signature *f = find_signature(c, name);
    return f ? f->result : missing;
}
static bool sl_has_self(const Compiler *c, Bytes name) {
    const Signature *f = find_signature(c, name);
    return f && f->has_self;
}
static size_t sl_arg_count(const Compiler *c, Bytes name) {
    const Signature *f = find_signature(c, name);
    require(f != NULL, "missing signature");
    return f->count;
}
static Bytes sl_arg_type(const Compiler *c, Bytes name, size_t i) {
    const Signature *f = find_signature(c, name);
    require(f && i < f->count, "parameter index out of range");
    return c->parameters.data[f->first + i];
}

static size_t sl_local_count(const Compiler *c) { return c->locals.len; }
static void sl_push_local(Compiler *c, Bytes name, Bytes type, bool writable) {
    Local local = {name, type, writable};
    PUSH(c->locals, local);
}
static void sl_rewind_locals(Compiler *c, size_t count) {
    require(count <= c->locals.len, "invalid scope");
    c->locals.len = count;
}
static const Local *find_local(const Compiler *c, Bytes name) {
    for (size_t i = c->locals.len; i > 0; --i)
        if (equal(c->locals.data[i-1].name, name)) return &c->locals.data[i-1];
    return NULL;
}
static Bytes sl_local_type(const Compiler *c, Bytes name) {
    const Local *local = find_local(c, name);
    return local ? local->type : missing;
}
static bool sl_writable(const Compiler *c, Bytes name) {
    const Local *local = find_local(c, name);
    return local && local->writable;
}

// Keep the output private until the entire translation succeeds.
static void sl_write(Compiler *c, Bytes text) {
    if (!text.len) return;
    size_t end = add(c->output.len, text.len);
    RESERVE(c->output, end);
    memcpy(c->output.data + c->output.len, text.data, text.len);
    c->output.len = end;
}

#undef PUSH
#undef RESERVE
