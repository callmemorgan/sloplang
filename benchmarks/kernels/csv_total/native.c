static Bytes input;
static size_t column;

void bench_prepare(const uint8_t *data, size_t len) {
    size_t cut = 0;
    while (data[cut] != '\n') ++cut;
    column = sl_parse_num((Bytes){data, cut});
    input = (Bytes){data + cut + 1, len - cut - 1};
}

int bench_run(int64_t *out) {
    __auto_type result = sl_0_total(input, column);
    if (result.tag == 1) {
        out[0] = (int64_t)result.data.p_Ok;
        return 0;
    }
    out[0] = result.data.p_Err.tag;
    out[1] = (int64_t)result.data.p_Err.data.p_0_MissingColumn;
    return 1;
}
