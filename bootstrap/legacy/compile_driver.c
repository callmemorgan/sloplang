// Keep every source alive until all borrowed slices have been consumed,
// including those printed in a diagnostic.
#include <setjmp.h>

static Compiler compiler;

#ifdef SLOP_TEMPLATE_TABLE
static inline size_t sl_generic_at(const Compiler *c, size_t i) {
    return SL_VEC_AT(ty_NodeId, c->templates, i).f_raw;
}
#endif

static void compile_unit(Compiler *c) {
#ifdef SLOP_TEMPLATE_TABLE
    // Adopt the complete table before checking can raise a diagnostic.
    // It travels with its compilation, including the session baseline.
    c->templates = sl_collect_templates(c);
#endif
    sl_compile(c);
}

static void parse_source(Compiler *c, Bytes source, bool tree_only) {
    // Validate the entire file, including bytes inside comments and strings.
    size_t end;
    size_t start = utf8_error_range(source, &end);
    if (start < source.len)
        diagnostic("lexical", start, end, (Diagnostic){.message = diagnostic_text("invalid UTF-8")});

    c->stack.len = 0;
    Parser p = {.source = source, .record = tree_only ? NULL : store_node, .context = c};
    p.current = look(p.source, 0);
    validate_token(&p);
    p.next = look(p.source, p.current.token.end);
    sl_parse(&p);
    require(p.current.start == p.source.len && p.nodes == 1, "incomplete parse");
}

#include "modules.h"

static void clear_unit(Compiler *c) {
    free((void *)c->source.data);
    free(c->root_dir);
    for (size_t i = 0; i < c->modules.len; ++i) {
        Module *file = &c->modules.data[i];
        free(file->path);
        free((void *)file->source.data);
        free(file->bindings.data);
    }
    free(c->modules.data);
    free(c->file_nodes.data);
#ifdef SLOP_TEMPLATE_TABLE
    slop_vec_drop(&c->templates);
#else
    free(c->templates.data);
#endif
    free(c->uses.data);
    free(c->arguments.data);
    free(c->instances.data);
    for (size_t i = 0; i < c->names.len; ++i) free(c->names.data[i]);
    free(c->names.data);
    free(c->nodes.data);
    free(c->children.data);
    free(c->stack.data);
    free(c->signatures.data);
    free(c->parameters.data);
    free(c->locals.data);
    free(c->definitions.data);
    free(c->output.data);
    free(c->cached);
    *c = (Compiler){0};
}

static void release_compiler(void) {
    clear_unit(&compiler);
    clear_unit(&checked_base);
}

static void parse_stdin_unit(bool tree_only) {
    parse_source(&compiler, compiler.source, tree_only);
    if (!tree_only && !compiler.spans_only) {
        size_t program = sl_root(&compiler);
        for (size_t i = 0; i < sl_arity(&compiler, program); ++i) {
            size_t item = sl_child(&compiler, program, i);
            if (equal(sl_tag(&compiler, item), diagnostic_text("use")))
                module_error(&compiler, item, "use_requires_file", "use requires --file");
        }
    }
}

// Each request contains a decimal byte length, LF, and a complete source.
// EOF is valid between requests. No labels or cached C come from the client.
static bool read_frame(void) {
    int ch = fgetc(stdin);
    if (ch == EOF) {
        require(!ferror(stdin), "session input error");
        return false;
    }
    size_t length = 0;
    do {
        require(ch >= '0' && ch <= '9', "expected session byte count");
        size_t digit = (size_t)(ch - '0');
        require(length <= (PTRDIFF_MAX - digit) / 10, "session input too large");
        length = 10 * length + digit;
        ch = fgetc(stdin);
    } while (ch != '\n');
    uint8_t *source = malloc(length ? length : 1);
    require(source != NULL, "out of memory");
    compiler.source = (Bytes){source, length};
    require(fread(source, 1, length, stdin) == length, "truncated session input");
    return true;
}

static void accept_frame(void) {
    size_t checked = sub(compiler.definitions.len, compiler.reused);
    size_t specializations = 0;
    for (size_t i = 0; i < compiler.definitions.len; ++i)
        if (sl_template_of(&compiler, compiler.definitions.data[i].node)) ++specializations;
    printf("{\"bytes\":%zu,\"reused\":%zu,\"checked\":%zu",
           compiler.output.len, compiler.reused, checked);
    if (specializations) printf(",\"specializations\":%zu", specializations);
    puts("}");
    require(fwrite(compiler.output.data, 1, compiler.output.len, stdout) == compiler.output.len,
            "output error");
    // Hold only the first successfully checked version, even across a
    // failed edit or a successful candidate with a different interface.
    if (!checked_base.session) {
        checked_base = compiler;
        compiler = (Compiler){0};
    }
}

// The candidate and the baseline have static storage. Recover only during
// a check, after the complete frame has been read. Broken invariants and
// transport errors still terminate the session.
static jmp_buf frame_error;
static void abandon_frame(void) { longjmp(frame_error, 1); }

static void check_frame(const char *file, const char *root) {
    if (setjmp(frame_error) == 0) {
        reject_frame = abandon_frame;
        compiler.session = true;
        compiler.compiler_mode = !file;
        if (file) load_modules(&compiler, file, root, true);
        else parse_stdin_unit(false);
        compile_unit(&compiler);
        accept_frame();
    }
    reject_frame = NULL;
    diagnostic_file = NULL;
    diagnostic_source = missing;
}

static int run_session(const char *file, const char *root) {
    json_diagnostics = true;
    while (read_frame()) {
        check_frame(file, root);
        require(fflush(stdout) == 0 && !ferror(stdout), "output error");
        clear_unit(&compiler);
    }
    return 0;
}

// Focus needs top-level boundaries before accepting an edit. Do not load
// imports or send a record for every node in every unchanged function.
static void write_spans(const Compiler *c) {
    size_t root = sl_root(c);
    putchar('[');
    for (size_t i = 0; i < sl_arity(c, root); ++i) {
        size_t id = sl_child(c, root, i);
        const SyntaxNode *d = get_node(c, id);
        const SyntaxNode *name = get_node(c, sl_child(c, id, 0));
        if (i) putchar(',');
        putchar('[');
        write_json_string(stdout, d->tag);
        printf(",%zu,%zu,%zu,%zu,%zu]", d->is_public ? d->number : d->start,
               d->start, d->end, name->start, name->end);
    }
    puts("]");
}

// The byte ranges refer to the exact buffer normal compilation would write.
static void write_index(Compiler *c) {
    static const char *const labels[] = {"io","fs","alloc","args","clock","state","parallel","env"};
    putchar('[');
    for (size_t i = 0; i < c->definitions.len; ++i) {
        const Definition *d = &c->definitions.data[i];
        if (i) putchar(',');
        fputs("{\"file\":", stdout);
        if (c->modules.len)
            write_json_string(stdout, diagnostic_text(c->modules.data[sl_module_of(c,d->node)].path));
        else fputs("null", stdout);
        fputs(",\"name\":", stdout);
        write_json_string(stdout, sl_original(c, sl_child(c,d->node,0)));
        if (sl_template_of(c, d->node)) {
            fputs(",\"specialization\":", stdout);
            write_json_string(stdout, display_name(c, sl_text(c, sl_child(c,d->node,0))));
        }
        printf(",\"start\":%zu,\"end\":%zu,\"c_start\":%zu,\"c_end\":%zu,\"effects\":",
               sl_source_start(c,d->node), sl_source_end(c,d->node), d->start, d->end);
        if (c->compiler_mode) fputs("null", stdout);
        else {
            putchar('[');
            size_t bits = sl_number_of(c, d->node);
            bool first = true;
            for (size_t j = 0; j < sizeof labels / sizeof labels[0]; ++j) {
                if (bits & (1u << j)) {
                    printf("%s\"%s\"", first ? "" : ",", labels[j]);
                    first = false;
                }
            }
            putchar(']');
        }
        putchar('}');
    }
    puts("]");
}

static int usage(void) {
    fputs("usage: slopc [--json] [--index] [--compiler | --tree | --spans] < source.slop\n"
          "       slopc --compiler --session < framed-sources\n"
          "       slopc --session --file PATH [--root DIR] --overlay-stdin < framed-sources\n"
          "       slopc [--json] [--index] --file PATH [--root DIR] [--overlay-stdin]\n"
          "       ordinary programs accept --target native|wasm32-wasi\n", stderr);
    return 2;
}

int main(int argc, char **argv) {
    bool tree_only = false, overlay = false, target = false, session = false;
    const char *file = NULL, *root = NULL;
    for (int i = 1; i < argc; ++i) {
        bool mode_set = compiler.compiler_mode || tree_only || compiler.spans_only;
        if (!json_diagnostics && !strcmp(argv[i], "--json")) json_diagnostics = true;
        else if (!session && !strcmp(argv[i], "--session")) session = true;
        else if (!compiler.index_mode && !strcmp(argv[i], "--index")) compiler.index_mode = true;
        else if (!target && !strcmp(argv[i], "--target")) {
            target = true;
            if (++i == argc) return usage();
            if (!strcmp(argv[i], "wasm32-wasi")) compiler.wasm_mode = true;
            else if (strcmp(argv[i], "native")) return usage();
        }
        else if (!mode_set && !strcmp(argv[i], "--tree")) tree_only = true;
        else if (!mode_set && !strcmp(argv[i], "--spans")) compiler.spans_only = true;
        else if (!mode_set && !strcmp(argv[i], "--compiler")) compiler.compiler_mode = true;
        else if (!overlay && !strcmp(argv[i], "--overlay-stdin")) overlay = true;
        else if (!strcmp(argv[i], "--file") || !strcmp(argv[i], "--root")) {
            const char **option = !strcmp(argv[i], "--file") ? &file : &root;
            if (*option || ++i == argc || !*argv[i] || !strncmp(argv[i], "--", 2)) return usage();
            *option = argv[i];
        } else return usage();
    }
    if (file ? (tree_only || compiler.compiler_mode) : (root || overlay)) return usage();
    if (compiler.spans_only && (file || compiler.index_mode || target)) return usage();
    if ((tree_only && compiler.index_mode) || (target && (tree_only || compiler.compiler_mode))) return usage();
    if (session && (target || compiler.index_mode || (file ? !overlay : !compiler.compiler_mode)))
        return usage();

    require(atexit(release_compiler) == 0, "cannot register cleanup");
    if (session) return run_session(file, root);
    if (file) load_modules(&compiler, file, root, overlay);
    else {
        compiler.source = read_source();
        parse_stdin_unit(tree_only);
    }
    if (compiler.spans_only) write_spans(&compiler);
    else if (!tree_only) compile_unit(&compiler);
    if (compiler.index_mode) write_index(&compiler);
    else if (compiler.output.len)
        require(fwrite(compiler.output.data, 1, compiler.output.len, stdout) == compiler.output.len,
                "output error");
    require(fflush(stdout) == 0 && !ferror(stdout), "output error");
    return 0;
}
