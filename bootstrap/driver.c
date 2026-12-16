// The scanner decides the kind and end of each token.
int main(void) {
#ifdef SLOP_HOST
    Bytes source = read_stdin(SIZE_MAX);
#else
    Bytes source = read_source();
#endif
    size_t start = 0;
    for (;;) {
#ifdef SLOP_HOST
        // Exercise the live Slop cursor when probing a repaired compiler.
        ty_Lookahead token = sl_scan_one(source, start, false);
        sl_print_bytes(token.f_kind);
        printf(" %zu\n", token.f_end);
        size_t end = token.f_end;
#else
        Token token = scan_one(source, start);
        printf("%s %zu\n", token.kind, token.end);
        size_t end = token.end;
#endif
        if (start == source.len) break;
        start = end;
    }
    free((void *)source.data);
    require(fflush(stdout) == 0 && !ferror(stdout), "output error");
    return 0;
}
