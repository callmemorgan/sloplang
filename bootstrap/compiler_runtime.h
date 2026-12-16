// Per-compilation storage. Bytes borrow a source buffer, a qualified name
// or a static literal. Source ranges are always local to the node's file.
// Nodes and child links use indices, which stay valid across reallocations.
typedef struct {
    Bytes tag;
    // Expressions carry a type, declarations can cache a numeric fact.
    union { Bytes type; size_t number; };
    size_t start, end, first, count;
    // At most 512 after validation, or 513 while checking the next parent.
    uint16_t height;
    bool is_public, numeric, sealed;
    enum { UNCHECKED_CALL, EXPLICIT_ARGS, IMPLICIT_SELF } receiver;
} SyntaxNode;

// File builds keep a parallel table indexed by node ID. Stdin uses this
// only if type applications need canonical names.
typedef struct { size_t file, target; Bytes qualified; size_t use, enclosing; } FileNode;
typedef struct { size_t decl, first, instance; } TypeUse;

typedef struct { Bytes name, result; size_t first, count; bool has_self; } Signature;
typedef struct { Bytes name, type; bool writable; } Local;
typedef struct { size_t node, start, end; } Definition;

#define ARRAY(T) struct { T *data; size_t len, cap; }
typedef struct { Bytes name; bool type_space; size_t decl; } Binding;
typedef struct {
    char *path;
    Bytes source;
    size_t root;
    ARRAY(Binding) bindings;
    // The active import chain doubles as an iterative depth-first walk.
    size_t parent, next;
    bool complete;
} Module;

typedef struct {
    Bytes source;  // Stdin only.
    bool compiler_mode;
    bool wasm_mode, index_mode, spans_only;
    size_t local_base;
    ARRAY(Definition) definitions;
    // Session mode keeps only one checked base. A candidate borrows C spans
    // from that base, never node annotations or externally supplied proofs.
    bool session;
    Bytes *cached;
    size_t reused, header_count;
    char *root_dir;
    size_t current_file;
    ARRAY(Module) modules;
    ARRAY(FileNode) file_nodes;
    ARRAY(uint8_t *) names;
#ifdef SLOP_TEMPLATE_TABLE
    SlopVec templates;
#else
    ARRAY(size_t) templates;  // Previous compiler ABI for independent rebuilds.
#endif
    ARRAY(TypeUse) uses;
    ARRAY(Bytes) arguments;
    ARRAY(size_t) instances;
    size_t root_capacity, cloned_nodes, copied_pattern, cached_count;
    ARRAY(SyntaxNode) nodes;
    ARRAY(size_t) children;
    ARRAY(size_t) stack;
    ARRAY(Signature) signatures;
    ARRAY(Bytes) parameters;
    ARRAY(Local) locals;
    ARRAY(uint8_t) output;
    Bytes via[16];
    size_t via_count;
    bool via_truncated;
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
    // Keep the declaration's own span and layout for the checker. The
    // streaming parser still emits the full public wrapper for --tree.
    if (equal(tag, diagnostic_text("public"))) {
        require(count == 1, "invalid public declaration");
        SyntaxNode *decl = &c->nodes.data[c->stack.data[base]];
        decl->is_public = true;
        // A syntax-only span query runs no later annotation passes.
        if (c->spans_only) { decl->number = start; decl->numeric = true; }
        return;
    }
    SyntaxNode node = {.tag = tag, .type = missing, .start = start, .end = end,
                       .first = c->children.len, .count = count, .height = 1};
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
    if (c->modules.len) {
        FileNode metadata = {.file = c->current_file};
        PUSH(c->file_nodes, metadata);
    }
    PUSH(c->stack, c->nodes.len - 1);
}

static const SyntaxNode *get_node(const Compiler *c, size_t n) {
    require(n < c->nodes.len, "node index out of range");
    require(!c->nodes.data[n].sealed, "unexpected access to a reused function body");
    return &c->nodes.data[n];
}

static bool sl_compiler_mode(const Compiler *c) { return c->compiler_mode; }
static inline bool sl_wasm_mode(const Compiler *c) { return c->wasm_mode; }
static inline bool sl_index_mode(const Compiler *c) { return c->index_mode; }
static size_t sl_root(const Compiler *c) {
    require(c->stack.len == 1, "missing tree root");
    return c->stack.data[0];
}
static Bytes sl_tag(const Compiler *c, size_t n) { return get_node(c, n)->tag; }
static inline size_t sl_module_count(const Compiler *c) { return c->modules.len; }
static inline size_t sl_module_of(const Compiler *c, size_t n) {
    get_node(c, n);
    return c->modules.len ? c->file_nodes.data[n].file : 0;
}
static inline size_t sl_module_root(const Compiler *c, size_t file) {
    require(file < c->modules.len, "module index out of range");
    return c->modules.data[file].root;
}
static inline size_t sl_use_target(const Compiler *c, size_t n) {
    (void)get_node(c, n);
    require(n < c->file_nodes.len, "invalid module node");
    return c->file_nodes.data[n].target;
}
static inline bool sl_is_public(const Compiler *c, size_t n) { return get_node(c, n)->is_public; }
static inline size_t sl_source_start(const Compiler *c, size_t n) { return get_node(c, n)->start; }
static inline size_t sl_source_end(const Compiler *c, size_t n) { return get_node(c, n)->end; }
static inline Bytes sl_original(const Compiler *c, size_t n) {
    const SyntaxNode *node = get_node(c, n);
    Bytes source = c->modules.len ? c->modules.data[sl_module_of(c, n)].source : c->source;
    return slice(source, node->start, node->end);
}
static Bytes sl_text(const Compiler *c, size_t n) {
    if (n < c->file_nodes.len && c->file_nodes.data[n].qualified.len) {
        (void)get_node(c, n);
        return c->file_nodes.data[n].qualified;
    }
    return sl_original(c, n);
}
static size_t sl_arity(const Compiler *c, size_t n) { return get_node(c, n)->count; }
static size_t sl_child(const Compiler *c, size_t n, size_t i) {
    const SyntaxNode *node = get_node(c, n);
    require(i < node->count, "child index out of range");
    return c->children.data[node->first + i];
}

// Postorder IDs are unique inside a function. Number temporaries from the
// function's first leaf so an earlier edit cannot rename them.
static inline void sl_section(Compiler *c, size_t node) {
    if (node) {
        c->local_base = sl_child(c, node, 0);
        if (c->index_mode || c->session) {
            Definition definition = {node, c->output.len, 0};
            PUSH(c->definitions, definition);
        }
    } else {
        c->local_base = 0;
        if (c->index_mode || c->session) {
            require(c->definitions.len != 0, "missing definition");
            c->definitions.data[c->definitions.len - 1].end = c->output.len;
        }
    }
}

static inline size_t sl_relative_id(const Compiler *c, size_t id) {
    (void)get_node(c, id);
    return sub(id, c->local_base);
}

static inline void append_module(Compiler *c, char *path, size_t parent) {
    Module m = {.path = path, .parent = parent};
    PUSH(c->modules, m);
}

// Keep each original root for name resolution. The existing checker and
// emitter walk a second root containing only declarations, entry file first.
static inline void collect_declarations(Compiler *c) {
    c->current_file = 0;
    c->stack.len = 0;
    for (size_t file = 0; file < c->modules.len; ++file) {
        size_t root = sl_module_root(c, file);
        for (size_t i = 0; i < sl_arity(c, root); ++i) {
            size_t item = sl_child(c, root, i);
            if (!equal(sl_tag(c, item), diagnostic_text("use"))) PUSH(c->stack, item);
        }
    }
    size_t entry = sl_module_root(c, 0);
    store_node(c, sl_tag(c, entry), sl_source_start(c, entry), sl_source_end(c, entry), c->stack.len);
}

// Slop chooses which declarations are visible in each namespace.
static inline size_t sl_lookup(const Compiler *c, size_t file, Bytes name, bool type_space) {
    require(file < c->modules.len, "module index out of range");
    const Module *m = &c->modules.data[file];
    for (size_t i = 0; i < m->bindings.len; ++i) {
        const Binding *b = &m->bindings.data[i];
        if (b->type_space == type_space && equal(b->name, name)) return b->decl;
    }
    return 0;
}
static inline void sl_add_binding(Compiler *c, size_t file, Bytes name, bool type_space, size_t decl) {
    require(file < c->modules.len, "module index out of range");
    Binding binding = {name, type_space, decl};
    PUSH(c->modules.data[file].bindings, binding);
}

// A leading digit cannot occur in a Slop identifier. The C emitter adds
// its usual prefix, so the resulting identifier is valid in C as well.
static uint8_t *name_buffer(Compiler *c, size_t length) {
    uint8_t *data = malloc(length);
    require(data != NULL, "out of memory");
    PUSH(c->names, data);
    return data;
}
static inline void sl_qualify(Compiler *c, size_t n, size_t owner) {
    require(owner < c->modules.len && equal(sl_tag(c, n), diagnostic_text("NAME")),
            "invalid name qualification");
    Bytes raw = sl_original(c, n);
    char prefix[3 * sizeof(size_t) + 2];
    int written = snprintf(prefix, sizeof prefix, "%zu_", owner);
    require(written > 0 && (size_t)written < sizeof prefix, "invalid module prefix");
    size_t len = add((size_t)written, raw.len);
    uint8_t *name = name_buffer(c, len);
    memcpy(name, prefix, (size_t)written);
    memcpy(name + written, raw.data, raw.len);
    c->file_nodes.data[n].qualified = (Bytes){name, len};
}

static void sl_error_at(Compiler *, size_t, Bytes);
#include "instances.h"

// Intern an ordered tuple of resolved names. Slop validates the application
// and supplies its arguments bottom-up, so equal instances share a descriptor
// across files regardless of source whitespace. Generic declarations may
// appear between two Result descriptors. Keep their numbering independent.
static inline void sl_specialize(Compiler *c, size_t n) {
    size_t root = sl_root(c), count = sl_arity(c, n);
    require(equal(sl_tag(c, n), diagnostic_text("type_apply")) && count > 1,
            "invalid application");
    ensure_metadata(c);
    // Vec uses one unboxed storage ABI. Prefix the resolved element key
    // so Slop can take slices for the loan, owner and view without a
    // layout declaration or a new global ordinal for each constructor.
    if (equal(sl_text(c, sl_child(c, n, 0)), diagnostic_text("Vec"))) {
        require(count == 2, "invalid vector application");
        Bytes item = sl_text(c, sl_child(c, n, 1));
        size_t len = add(6, item.len);
        uint8_t *key = name_buffer(c, len);
        memcpy(key, "0L0V0W", 6);
        memcpy(key + 6, item.data, item.len);
        c->file_nodes.data[n].qualified = (Bytes){key, len};
        return;
    }
    size_t ordinal = 0;
    for (size_t i = sl_arity(c, root); i > 0; --i) {
        size_t prior = sl_child(c, root, i - 1);
        if (!equal(sl_tag(c, prior), sl_tag(c, n))) continue;
        ++ordinal;
        if (sl_arity(c, prior) != count) continue;
        size_t j = 0;
        while (j < count && equal(sl_text(c, sl_child(c, prior, j)),
                                  sl_text(c, sl_child(c, n, j)))) ++j;
        if (j == count) {
            c->file_nodes.data[n].qualified = sl_text(c, prior);
            return;
        }
    }
    // 0R cannot begin a Slop identifier or a qualified module name.
    char key[3 * sizeof(size_t) + 4];
    int written = snprintf(key, sizeof key, "0R%zu", ordinal);
    require(written > 0 && (size_t)written < sizeof key, "invalid type key");
    size_t len = (size_t)written;
    uint8_t *name = name_buffer(c, len);
    memcpy(name, key, len);
    c->file_nodes.data[n].qualified = (Bytes){name, len};
    append_declaration(c, n);
}

static void select_source(const Compiler *c, size_t file) {
    if (c->modules.len) {
        diagnostic_file = c->modules.data[file].path;
        diagnostic_source = c->modules.data[file].source;
    }
}

// Turn an internal type or callee back into an unambiguous source name.
static Bytes display_symbol(Compiler *c, Bytes name) {
    if (!c->modules.len || !name.len || name.data[0] < '0' || name.data[0] > '9') return name;
    size_t file = 0, i = 0;
    while (i < name.len && name.data[i] >= '0' && name.data[i] <= '9') {
        file = file * 10 + name.data[i++] - '0';
        if (file >= c->modules.len) return name;
    }
    if (i == name.len || name.data[i] != '_') return name;
    const char *path = c->modules.data[file].path + strlen(c->root_dir);
    if (*path == '/') ++path;
    size_t prefix = strlen(path);
    size_t length = add(prefix, name.len - i);
    uint8_t *text = name_buffer(c, length);
    memcpy(text, path, prefix);
    text[prefix] = '.';
    memcpy(text + prefix + 1, name.data + i + 1, name.len - i - 1);
    return (Bytes){text, length};
}

// Expanding Pair[T,T] recursively can make a name exponentially larger
// than its interned representation. Bound the text and stop walking the
// graph as soon as the budget is exhausted.
typedef struct { uint8_t text[2048]; size_t len; bool full; } TypeLabel;

static void label_part(TypeLabel *label, Bytes text) {
    if (label->full) return;
    if (text.len > sizeof label->text - label->len) { label->full = true; return; }
    if (text.len) memcpy(label->text + label->len, text.data, text.len);
    label->len += text.len;
}

static void describe_key(Compiler *c, Bytes name, TypeLabel *label, size_t depth) {
    if (label->full) return;
    if (depth > 128) { label->full = true; return; }
    if (name.len > 2 && name.data[0] == '0' && strchr("LVW", name.data[1])) {
        bool view = name.data[1] == 'W';
        size_t first = view ? 2 : name.data[1] == 'V' ? 4 : 6;
        if (name.len > first) {
            label_part(label, diagnostic_text(view ? "view Vec[" : "Vec["));
            describe_key(c, slice(name, first, name.len), label, depth + 1);
            label_part(label, diagnostic_text("]"));
            return;
        }
    }
    bool result = name.len > 2 && name.data[0] == '0' && name.data[1] == 'R';
    bool generic = name.len > 2 && name.data[0] == '0' && name.data[1] == 'G';
    size_t decl = 0;
    if (result) {
        size_t root = sl_root(c);
        for (size_t i = sl_arity(c, root); i > 0; --i) {
            size_t d = sl_child(c, root, i - 1);
            if (equal(sl_tag(c, d), diagnostic_text("type_apply")) && equal(sl_text(c, d), name)) {
                decl = d;
                break;
            }
        }
    } else if (generic) {
        for (size_t i = 0; i < c->instances.len; ++i) {
            size_t d = c->instances.data[i];
            if (equal(sl_text(c, sl_child(c, d, 0)), name)) { decl = d; break; }
        }
    }
    if (!decl) { label_part(label, display_symbol(c, name)); return; }
    Bytes base = result ? diagnostic_text("Result") : sl_text(c, sl_child(c, sl_template_of(c, decl), 0));
    label_part(label, display_symbol(c, base));
    label_part(label, diagnostic_text("["));
    size_t count = result ? 2 : parameter_count(c, sl_template_of(c, decl));
    for (size_t i = 0; i < count && !label->full; ++i) {
        if (i) label_part(label, diagnostic_text(","));
        Bytes t = result ? sl_text(c, sl_child(c, decl, i+1)) : sl_type_arg(c, decl, i);
        describe_key(c, t, label, depth + 1);
    }
    label_part(label, diagnostic_text("]"));
}

static Bytes display_name(Compiler *c, Bytes name) {
    if (name.len <= 2 || name.data[0] != '0' || !strchr("GRLVW", name.data[1]))
        return display_symbol(c, name);
    TypeLabel label = {0};
    describe_key(c, name, &label, 0);
    // Retain a distinguishing suffix on a truncated index entry.
    size_t len = label.full ? add(label.len, add(4, name.len)) : label.len;
    uint8_t *dest = name_buffer(c, len);
    memcpy(dest, label.text, label.len);
    if (label.full) {
        memcpy(dest + label.len, "...#", 4);
        memcpy(dest + label.len + 4, name.data, name.len);
    }
    return (Bytes){dest, len};
}

static void sl_note(Compiler *c, size_t n, Bytes type) {
    (void)get_node(c, n);
    c->nodes.data[n].numeric = false;
    c->nodes.data[n].type = type;
}
static Bytes sl_type_of(const Compiler *c, size_t n) {
    const SyntaxNode *node = get_node(c, n);
    return node->numeric ? missing : node->type;
}
static inline void sl_note_number(Compiler *c, size_t n, size_t value) {
    (void)get_node(c, n);
    c->nodes.data[n].numeric = true;
    c->nodes.data[n].number = value;
}
static inline size_t sl_number_of(const Compiler *c, size_t n) {
    const SyntaxNode *node = get_node(c, n);
    return node->numeric ? node->number : 0;
}
static inline size_t sl_record_limit(const Compiler *c) {
    // WASI uses 32-bit pointers and words even on a 64-bit build host.
    return c->wasm_mode ? INT32_MAX / 4u : PTRDIFF_MAX / sizeof(size_t);
}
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
    select_source(c, sl_module_of(c, n));
    diagnostic("compile", node->start, node->end, (Diagnostic){.message = message});
}
static inline void sl_via(Compiler *c, Bytes name) {
    if (c->via_count < sizeof c->via / sizeof *c->via)
        c->via[c->via_count++] = display_name(c, name);
    else c->via_truncated = true;
}

static inline void sl_problem(Compiler *c, size_t file, size_t start, size_t end,
                              Bytes code, Bytes message, Bytes expected,
                              Bytes actual, Bytes callee, size_t argument) {
    require(c->modules.len ? file < c->modules.len : file == 0, "invalid diagnostic file");
    Bytes source = c->modules.len ? c->modules.data[file].source : c->source;
    require(start <= end && end <= source.len, "invalid diagnostic span");
    select_source(c, file);
    Diagnostic d = {.code = code, .message = message, .expected = display_name(c, expected),
                    .actual = display_name(c, actual), .callee = display_name(c, callee),
                    .argument = argument, .via = c->via, .via_count = c->via_count,
                    .via_truncated = c->via_truncated};
    if (equal(code, diagnostic_text("missing_case"))) d.missing = d.expected;
    if (equal(code, diagnostic_text("receiver_type"))) d.receiver = diagnostic_text("self");
    diagnostic("compile", start, end, d);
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
static inline Bytes sl_local_name(const Compiler *c, size_t i) {
    require(i < c->locals.len, "invalid local index");
    return c->locals.data[i].name;
}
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

// Parse once with the startup C locale. The generated hex literal carries
// the exact binary64 value, including subnormals, into the target compiler.
#include <float.h>
#include <math.h>
static inline void sl_write_real(Compiler *c, size_t id) {
    _Static_assert(FLT_RADIX == 2 && DBL_MANT_DIG == 53 && DBL_MAX_EXP == 1024 &&
                   DBL_MIN_EXP == -1021, "Slop requires binary64 doubles");
    Bytes src = sl_original(c, sl_child(c, id, 0));
    char *decimal = (char *)name_buffer(c, add(src.len, 1));
    memcpy(decimal, src.data, src.len);
    decimal[src.len] = 0;
    char *end = NULL;
    double value = strtod(decimal, &end);
    if (end == decimal || end != decimal + src.len || !isfinite(value))
        sl_error_at(c, id, diagnostic_text("floating literal out of range"));
    char hex[64];
    int n = snprintf(hex, sizeof hex, "((double)%.13a)", value);
    require(n > 0 && (size_t)n < sizeof hex, "cannot format floating literal");
    sl_write(c, (Bytes){(const uint8_t *)hex, (size_t)n});
}

#include "recheck.h"
