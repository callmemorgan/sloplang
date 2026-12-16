// A session owns one immutable, fully checked baseline. No annotations,
// addresses or code from outside the process are eligible for reuse.
static Compiler checked_base;

static size_t first_leaf(const Compiler *c, size_t id) {
    while (sl_arity(c, id)) id = sl_child(c, id, 0);
    return id;
}

// A declaration occupies one contiguous postorder interval. Compare the
// bytes AND the parser's shape (including offsets and child links), so a
// change to surrounding tokens cannot silently change the interpretation.
// A signature comparison stops at the last child before the body.
static bool same_declaration(const Compiler *c, size_t id, size_t old, bool signature) {
    const Compiler *b = &checked_base;
    const SyntaxNode *p = get_node(c, id), *q = get_node(b, old);
    if (p->count != q->count || p->is_public != q->is_public || !equal(p->tag, q->tag))
        return false;
    size_t file = sl_module_of(c, id);
    if (file != sl_module_of(b, old)) return false;
    Bytes source = c->modules.len ? c->modules.data[file].source : c->source;
    Bytes prior = b->modules.len ? b->modules.data[file].source : b->source;
    size_t first = first_leaf(c, id), prev = first_leaf(b, old);
    size_t last = signature ? sl_child(c, id, p->count - 2) : id;
    size_t past = signature ? sl_child(b, old, q->count - 2) : old;
    if (last - first != past - prev ||
        !equal(slice(source, p->start, sl_source_end(c, last)),
               slice(prior, q->start, sl_source_end(b, past)))) return false;
    for (size_t i = 0; i <= last - first; ++i) {
        const SyntaxNode *x = get_node(c, first + i), *y = get_node(b, prev + i);
        if (x->count != y->count || x->start - p->start != y->start - q->start ||
            x->end - p->start != y->end - q->start || x->is_public != y->is_public ||
            !equal(x->tag, y->tag)) return false;
        // The candidate has resolved header names and interned Result
        // instances from scratch. Their generated names must still match.
        if ((signature || !equal(p->tag, diagnostic_text("function"))) && c->modules.len) {
            Bytes now = c->file_nodes.data[first + i].qualified;
            Bytes before = b->file_nodes.data[prev + i].qualified;
            if (now.len != before.len || (now.len && !equal(now, before))) return false;
        }
        for (size_t j = 0; j < x->count; ++j)
            if (c->children.data[x->first + j] - first != b->children.data[y->first + j] - prev)
                return false;
    }
    return true;
}

// Reload every file. A changed symlink can retarget a use in an unchanged
// dependency without changing file order or the list of canonical names.
static bool same_imports(const Compiler *c, const Compiler *b) {
    if (c->modules.len != b->modules.len || strcmp(c->root_dir, b->root_dir)) return false;
    for (size_t file = 0; file < c->modules.len; ++file) {
        const Module *m = &c->modules.data[file], *previous = &b->modules.data[file];
        if (strcmp(m->path, previous->path) || (file && !equal(m->source, previous->source)))
            return false;
        size_t n = sl_arity(c, m->root);
        if (n != sl_arity(b, previous->root)) return false;
        for (size_t i = 0; i < n; ++i) {
            size_t id = sl_child(c, m->root, i), old = sl_child(b, previous->root, i);
            if (!equal(sl_tag(c, id), sl_tag(b, old))) return false;
            if (equal(sl_tag(c, id), diagnostic_text("use")) &&
                (sl_use_target(c, id) != sl_use_target(b, old) ||
                 !same_declaration(c, id, old, false))) return false;
        }
    }
    return true;
}

// Ordinary programs always rerun the global passes in effects.slop. They
// reconnect direct calls by name on the freshly resolved tree. Re-inspect
// any function whose local check supplied other facts to those passes.
// In particular, do not copy old node IDs or cached effect rows.
static bool needs_binding_pass(const Compiler *b, size_t old) {
    size_t header = sl_child(b, old, sl_arity(b, old) - 2);
    for (size_t j = header + 1; j < old; ++j) {
        // The checker bound the constructor or call to a concrete instance.
        // An unannotated call could acquire different effects on replay.
        if (sl_template_of(b, j)) return true;
        Bytes tag = sl_tag(b, j);
        if (equal(tag, diagnostic_text("variable"))) {
            // A named function supplied as a callback must still fit its
            // effect bound, even if the outer call never invokes it.
            if (sl_number_of(b, sl_child(b, j, 0))) return true;
        } else if (equal(tag, diagnostic_text("call"))) {
            size_t name = sl_child(b, j, 0);
            if (sl_type_of(b, name).len) return true;  // Contextual Ok or Err.
            size_t target = sl_number_of(b, name);
            // An indirect call points at a callback type. A file fold
            // points at a visitor with a different name and registers it
            // on another declaration (including walk_files predicates).
            if (target && (!equal(sl_tag(b, target), diagnostic_text("function")) ||
                           !equal(sl_text(b, name), sl_text(b, sl_child(b, target, 0)))))
                return true;
        }
    }
    return false;
}

// Called by Slop after the current header pass and entry point check. A
// change to any interface, or to declaration order, invalidates every body.
static inline void sl_begin_reuse(Compiler *c) {
    const Compiler *b = &checked_base;
    if (!c->session) return;
    size_t root = sl_root(c), n = sl_arity(c, root);
    c->header_count = n;
    if (!b->session) return;
    require(c->compiler_mode == b->compiler_mode &&
            (c->compiler_mode ? !c->modules.len && !b->modules.len : c->modules.len && b->modules.len) &&
            !c->wasm_mode && !b->wasm_mode && !c->index_mode && !b->index_mode &&
            !c->cached, "invalid recheck context");
    if (!c->compiler_mode && !same_imports(c, b)) return;
    // Only compare the source declarations and their signature layouts.
    // Both runs discover specializations from bodies after this point.
    if (c->templates.len != b->templates.len || b->header_count != n) return;
    for (size_t i = 0; i < c->templates.len; ++i) {
        if (!same_declaration(c, sl_generic_at(c, i), sl_generic_at(b, i), false)) return;
    }
    size_t base = sl_root(b);
    bool discovered = b->header_count != sl_arity(b, base);
    Bytes function = diagnostic_text("function");
    for (size_t i = 0; i < n; ++i) {
        size_t id = sl_child(c, root, i), old = sl_child(b, base, i);
        if (!same_declaration(c, id, old, equal(sl_tag(c, id), function))) return;
    }
    c->cached = calloc(c->nodes.len, sizeof *c->cached);
    c->cached_count = c->nodes.len;
    require(c->cached != NULL, "out of memory");
    size_t k = 0;
    for (size_t i = 0; i < n; ++i) {
        size_t id = sl_child(c, root, i);
        if (!equal(sl_tag(c, id), function)) continue;
        size_t old = sl_child(b, base, i);
        require(k < b->definitions.len && b->definitions.data[k].node == old,
                "mismatched base definitions");
        Definition def = b->definitions.data[k++];
        if (!same_declaration(c, id, old, false)) continue;
        // Revisit each site that can create an instance. Reusing even a
        // byte-identical caller could skip a definition or change its key.
        if ((!c->compiler_mode || discovered) && needs_binding_pass(b, old)) continue;
        Bytes output = {b->output.data, b->output.len};
        require(def.start < def.end, "empty definition in checked base");
        c->cached[id] = slice(output, def.start, def.end);
        ++c->reused;
        // Ordinary file checks still need syntax for direct effect edges.
        // Compiler mode has no such pass and can seal the entire body.
        if (!c->compiler_mode) continue;
        size_t header = sl_child(c, id, sl_arity(c, id) - 2);
        for (size_t j = header + 1; j < id; ++j) c->nodes.data[j].sealed = true;
    }
    for (; k < b->definitions.len; ++k)
        require(sl_template_of(b, b->definitions.data[k].node), "unmatched base definition");
}

static inline Bytes sl_cached(const Compiler *c, size_t id) {
    if (id >= c->cached_count) return missing;
    (void)get_node(c, id);
    return c->cached[id].len ? c->cached[id] : missing;
}
