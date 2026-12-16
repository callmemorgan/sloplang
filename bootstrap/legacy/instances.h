// Compiler-private storage for generic declarations. Slop resolves names,
// infers type arguments and checks the copies. No syntax is reparsed here.
// Use node IDs across all allocations. No caller keeps a pointer into an array.
static inline void ensure_metadata(Compiler *c) {
    if (c->file_nodes.len) return;
    RESERVE(c->file_nodes, c->nodes.len);
    memset(c->file_nodes.data, 0, sizeof(FileNode) * c->nodes.len);
    c->file_nodes.len = c->nodes.len;
}

static inline void sl_rename_node(Compiler *c, size_t n, Bytes name) {
    (void)get_node(c, n);
    ensure_metadata(c);
    c->file_nodes.data[n].qualified = name;
}

// Copying a definition appends child lists after the original root.
// Relocate the root's own contiguous list geometrically as it grows.
static inline void append_declaration(Compiler *c, size_t d) {
    SyntaxNode *root = &c->nodes.data[sl_root(c)];
    if (root->count >= c->root_capacity) {
        c->root_capacity = add(root->count, root->count + 8);
        size_t start = c->children.len;
        RESERVE(c->children, add(start, c->root_capacity));
        memcpy(c->children.data + start, c->children.data + root->first,
               root->count * sizeof(size_t));
        root->first = start;
        c->children.len = start + c->root_capacity;
    }
    c->children.data[root->first + root->count++] = d;
}

static inline size_t sl_generic_count(const Compiler *c) { return c->templates.len; }
#ifdef SLOP_TEMPLATE_TABLE
// The definition follows Slop's generated NodeId layout.
static inline size_t sl_generic_at(const Compiler *c, size_t i);
#else
static inline size_t sl_generic_at(const Compiler *c, size_t i) {
    require(i < c->templates.len, "invalid template index");
    return c->templates.data[i];
}
#endif

static inline void sl_detach_template(Compiler *c, size_t i) {
#ifndef SLOP_TEMPLATE_TABLE
    size_t d = sl_child(c, sl_root(c), i);
    PUSH(c->templates, d);
#else
    require(i < sl_arity(c, sl_root(c)), "invalid template position");
#endif
    SyntaxNode *root = &c->nodes.data[sl_root(c)];
    size_t *slot = c->children.data + root->first + i;
    memmove(slot, slot + 1, (root->count - i - 1) * sizeof *slot);
    --root->count;
}

static inline size_t sl_enclosing(const Compiler *c, size_t n) {
    (void)get_node(c, n);
    return n < c->file_nodes.len ? c->file_nodes.data[n].enclosing : 0;
}

static inline size_t sl_template_of(const Compiler *c, size_t n) {
    (void)get_node(c, n);
    size_t use = n < c->file_nodes.len ? c->file_nodes.data[n].use : 0;
    return use ? c->uses.data[use - 1].decl : 0;
}

static inline TypeUse *type_use(const Compiler *c, size_t n) {
    require(sl_template_of(c, n) != 0, "missing type bindings");
    return &c->uses.data[c->file_nodes.data[n].use - 1];
}

static inline size_t parameter_count(const Compiler *c, size_t decl) {
    return sl_arity(c, sl_child(c, decl, 1));
}

// The binding vector belongs to one use, even for nested inference. On
// interning, the copy of the definition shares that use's completed vector.
static inline void sl_begin_types(Compiler *c, size_t site, size_t decl) {
    ensure_metadata(c);
    require(!sl_template_of(c, site), "duplicate type bindings");
    TypeUse use = {decl, c->arguments.len, 0};
    size_t count = parameter_count(c, decl);
    if (count > 1048576 || c->arguments.len > 1048576 - count)
        sl_error_at(c, site, diagnostic_text("too many generic arguments"));
    PUSH(c->uses, use);
    c->file_nodes.data[site].use = c->uses.len;
    for (size_t i = 0; i < count; ++i) PUSH(c->arguments, missing);
}

static inline Bytes sl_type_arg(const Compiler *c, size_t site, size_t i) {
    const TypeUse *use = type_use(c, site);
    require(i < parameter_count(c, use->decl), "invalid type argument index");
    return c->arguments.data[use->first + i];
}
static inline void sl_assign_type(Compiler *c, size_t site, size_t i, Bytes name) {
    const TypeUse *use = type_use(c, site);
    require(!use->instance && i < parameter_count(c, use->decl), "invalid type assignment");
    c->arguments.data[use->first + i] = name;
}
static inline size_t sl_instance(const Compiler *c, size_t site) {
    return type_use(c, site)->instance;
}

static inline Bytes instance_key(Compiler *c) {
    // Neither a source identifier nor a module prefix can start with 0G.
    char key[3 * sizeof(size_t) + 4];
    int written = snprintf(key, sizeof key, "0G%zu", c->instances.len);
    require(written > 0 && (size_t)written < sizeof key, "invalid instance key");
    uint8_t *dest = name_buffer(c, (size_t)written);
    memcpy(dest, key, (size_t)written);
    return (Bytes){dest, (size_t)written};
}

// Parsed definitions are contiguous postorder trees. Copy the tree, leaving
// the parameter list out of the new declaration's immediate children. Every
// body has fresh annotations, a stable local numbering and its original spans.
static inline size_t clone_tree(Compiler *c, size_t site, size_t decl, bool definition) {
    size_t first = sl_child(c, decl, 0);
    size_t count = decl - first + 1;
    if (count > 1048576 || c->cloned_nodes > 1048576 - count)
        sl_error_at(c, site, diagnostic_text("generic expansion too large"));
    c->cloned_nodes += count;
    size_t offset = c->nodes.len - first;
    size_t copy = add(decl, offset);
    for (size_t id = first; id <= decl; ++id) {
        SyntaxNode node = *get_node(c, id);
        FileNode info = c->file_nodes.data[id];
        // The validation pass records which template parameters contribute
        // storage. The layout and effects of each copy start unknown.
        node.numeric = false;
        node.type = missing;
        node.receiver = UNCHECKED_CALL;
        info.use = 0;
        info.enclosing = definition ? copy : site;
        node.first = c->children.len;
        for (size_t i = 0; i < node.count; ++i) {
            if (definition && id == decl && i == 1) continue;
            size_t ch = sl_child(c, id, i);
            require(first <= ch && ch < id, "invalid template tree");
            PUSH(c->children, ch + offset);
        }
        if (definition && id == decl) --node.count;
        PUSH(c->nodes, node);
        PUSH(c->file_nodes, info);
    }
    return copy;
}

// Specializing a nested expected type must not annotate the shared
// signature. Keep its temporary copy local to this inference site.
static inline void sl_copy_pattern(Compiler *c, size_t site, size_t n) {
    require(sl_template_of(c, site) && equal(sl_tag(c, n), diagnostic_text("type_apply")),
            "invalid generic type pattern");
    c->copied_pattern = clone_tree(c, site, n, false);
}
static inline size_t sl_copied_pattern(const Compiler *c) { return c->copied_pattern; }

// Intern by declaration identity and ordered, resolved type keys. Register
// before checking nested references so same-type recursion closes a cycle.
static inline void sl_instantiate(Compiler *c, size_t site) {
    TypeUse *use = type_use(c, site);
    size_t count = parameter_count(c, use->decl);
    for (size_t i = 0; i < c->instances.len; ++i) {
        size_t prior = c->instances.data[i];
        const TypeUse *old = type_use(c, prior);
        if (old->decl != use->decl) continue;
        size_t j = 0;
        while (j < count && equal(c->arguments.data[old->first + j],
                                  c->arguments.data[use->first + j])) ++j;
        if (j == count) { use->instance = prior; return; }
    }
    size_t depth = 0;
    for (size_t d = sl_enclosing(c, site); d; d = c->file_nodes.data[d].target) {
        if (++depth >= 64)
            sl_error_at(c, site, diagnostic_text("generic specialization depth exceeded"));
    }
    if (c->instances.len >= 4096)
        sl_error_at(c, site, diagnostic_text("too many generic specializations"));
    size_t copy = clone_tree(c, site, use->decl, true);
    use->instance = copy;
    c->file_nodes.data[copy].use = c->file_nodes.data[site].use;
    c->file_nodes.data[copy].target = sl_enclosing(c, site);
    sl_rename_node(c, sl_child(c, copy, 0), instance_key(c));
    append_declaration(c, copy);
    PUSH(c->instances, copy);
}
