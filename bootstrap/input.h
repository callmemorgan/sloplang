// Shared input and progress checks for the two native drivers.
static Bytes read_source(void) {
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
    return (Bytes){data, len};
}

static Token scan_one(Bytes source, size_t start) {
    size_t len = source.len;
    Token token = sl_next_token(source, start);
    if (start == len) {
        require(token.end == len && strcmp(token.kind, "Eof") == 0, "missing EOF");
    } else {
        require(start < token.end && token.end <= len && strcmp(token.kind, "Eof") != 0,
                "invalid token span");
    }
    return token;
}
