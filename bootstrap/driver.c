// The scanner decides the kind and end of each token.
int main(void) {
    Bytes source = read_source();
    size_t start = 0;
    for (;;) {
        Token token = scan_one(source, start);
        printf("%s %zu\n", token.kind, token.end);
        if (start == source.len) break;
        start = token.end;
    }
    free((void *)source.data);
    require(fflush(stdout) == 0 && !ferror(stdout), "output error");
    return 0;
}
