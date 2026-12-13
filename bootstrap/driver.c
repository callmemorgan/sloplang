// Read stdin once. The scanner decides the kind and end of each token.
int main(void) {
    size_t len = 0, capacity = 4096;
    uint8_t *data = malloc(capacity);
    require(data != NULL, "out of memory");
    for (;;) {
        size_t n = fread(data + len, 1, capacity - len, stdin);
        if (!n) break;
        len += n;
        if (len == capacity) {
            capacity = add(capacity, capacity);
            data = realloc(data, capacity);
            require(data != NULL, "out of memory");
        }
    }
    require(!ferror(stdin), "input error");
    Bytes source = {data, len};
    size_t start = 0;
    for (;;) {
        Token token = sl_next_token(source, start);
        if (start == len) {
            require(token.end == len && strcmp(token.kind, "Eof") == 0, "missing EOF");
        } else {
            require(start < token.end && token.end <= len && strcmp(token.kind, "Eof") != 0,
                    "invalid token span");
        }
        printf("%s %zu\n", token.kind, token.end);
        if (start == len) break;
        start = token.end;
    }
    free(data);
    require(fflush(stdout) == 0 && !ferror(stdout), "output error");
    return 0;
}
