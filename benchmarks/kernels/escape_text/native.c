static Bytes input;
static size_t limit;
static SlopVec buffer;

void bench_prepare(const uint8_t *data, size_t len) {
    size_t cut = (size_t)((const uint8_t *)memchr(data, '\n', len) - data);
    limit = sl_parse_num((Bytes){data, cut});
    input = (Bytes){data + cut + 1, len - cut - 1};
}

int bench_run(int64_t *out) {
    __auto_type result = sl_0_escape(input, &buffer, limit);
    bench_use(buffer.data, buffer.len);
    if (result.tag == 1) {
        out[0] = (int64_t)result.data.p_Ok;
        return 0;
    }
    out[0] = (int64_t)result.data.p_Err.f_at;
    return 1;
}
