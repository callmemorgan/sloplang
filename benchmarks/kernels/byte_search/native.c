static Bytes needle, text;

void bench_prepare(const uint8_t *data, size_t len) {
    size_t cut = 0;
    while (data[cut] != '\n') ++cut;
    needle = (Bytes){data, cut};
    text = (Bytes){data + cut + 1, len - cut - 1};
}

int bench_run(int64_t *out) {
    __auto_type result = sl_0_search(text, needle);
    if (result.tag == 1) {
        out[0] = (int64_t)result.data.p_Ok.f_count;
        out[1] = (int64_t)result.data.p_Ok.f_first;
        out[2] = (int64_t)result.data.p_Ok.f_last;
        return 0;
    }
    out[0] = result.data.p_Err.tag;
    return 1;
}
