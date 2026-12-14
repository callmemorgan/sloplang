// One source unit on stdin, generated C on stdout. Keep the arena alive
// until all borrowed source slices have been consumed, including diagnostics.
static Compiler compiler;

// Validate the entire file, including bytes inside comments and strings.
// Report the same half-open span as a strict UTF-8 decoder.
static void validate_utf8(Bytes source) {
    const Bytes message = {(const uint8_t *)"invalid UTF-8", 13};
    for (size_t i = 0; i < source.len;) {
        size_t start = i;
        uint8_t lead = source.data[i++];
        if (lead < 0x80) continue;
        if (lead < 0xc2 || lead > 0xf4)
            diagnostic("lexical", start, i, message);
        unsigned count = lead < 0xe0 ? 1 : lead < 0xf0 ? 2 : 3;
        // Restrict the first continuation byte to rule out overlong
        // encodings, UTF-16 surrogates, and values above U+10FFFF.
        uint8_t lo = lead == 0xe0 ? 0xa0 : lead == 0xf0 ? 0x90 : 0x80;
        uint8_t hi = lead == 0xed ? 0x9f : lead == 0xf4 ? 0x8f : 0xbf;
        for (unsigned j = 0; j < count; ++j) {
            if (i == source.len || source.data[i] < lo || source.data[i] > hi)
                diagnostic("lexical", start, i, message);
            ++i;
            lo = 0x80;
            hi = 0xbf;
        }
    }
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
    bool tree_only = argc == 2 && !strcmp(argv[1], "--tree");
    if (argc == 2 && !strcmp(argv[1], "--compiler")) compiler.compiler_mode = true;
    else if (argc != 1 && !tree_only) {
        fputs("usage: slopc [--compiler | --tree] < source.slop\n", stderr);
        return 2;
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
