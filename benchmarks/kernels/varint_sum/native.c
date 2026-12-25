static Bytes input;

void bench_prepare(const uint8_t *data, size_t len) { input = (Bytes){data, len}; }

int bench_run(int64_t *out) {
    __auto_type result = sl_0_sum(input);
    if (result.tag == 1) {
        out[0] = (int64_t)result.data.p_Ok;
        return 0;
    }
    out[0] = result.data.p_Err.tag;
    out[1] = (int64_t)result.data.p_Err.data.p_0_Truncated;
    return 1;
}
