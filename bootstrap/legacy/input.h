// Shared input and progress checks for the two native drivers.
static Bytes read_source(void) { return read_stdin(SIZE_MAX); }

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
