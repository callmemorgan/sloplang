// One source unit on stdin, generated C on stdout. Keep the arena alive
// until all borrowed source slices have been consumed, including diagnostics.
static Compiler compiler;

// Validate the entire file, including bytes inside comments and strings.
// Report the same half-open span as a strict UTF-8 decoder.
static void validate_utf8(Bytes source) {
    size_t end;
    size_t start = utf8_error_range(source, &end);
    if (start < source.len)
        diagnostic("lexical", start, end, (Diagnostic){.message = diagnostic_text("invalid UTF-8")});
}

static void release_compiler(void) {
    free((void *)compiler.source.data);
    free(compiler.nodes.data);
    free(compiler.children.data);
    free(compiler.stack.data);
    free(compiler.signatures.data);
    free(compiler.parameters.data);
    free(compiler.locals.data);
    free(compiler.output.data);
}

int main(int argc, char **argv) {
    bool tree_only = false;
    for (int i = 1; i < argc; ++i) {
        bool mode_set = compiler.compiler_mode || tree_only;
        if (!json_diagnostics && !strcmp(argv[i], "--json")) json_diagnostics = true;
        else if (!mode_set && !strcmp(argv[i], "--tree")) tree_only = true;
        else if (!mode_set && !strcmp(argv[i], "--compiler")) compiler.compiler_mode = true;
        else {
            fputs("usage: slopc [--json] [--compiler | --tree] < source.slop\n", stderr);
            return 2;
        }
    }

    require(atexit(release_compiler) == 0, "cannot register cleanup");
    compiler.source = read_source();
    validate_utf8(compiler.source);
    Parser p = {.source = compiler.source, .record = tree_only ? NULL : store_node,
                .context = &compiler};
    p.current = look(p.source, 0);
    validate_token(&p);
    p.next = look(p.source, p.current.token.end);
    sl_parse(&p);
    require(p.current.start == p.source.len && p.nodes == 1, "incomplete parse");
    if (!tree_only) sl_compile(&compiler);
    if (compiler.output.len)
        require(fwrite(compiler.output.data, 1, compiler.output.len, stdout) == compiler.output.len,
                "output error");
    require(fflush(stdout) == 0 && !ferror(stdout), "output error");
    return 0;
}
