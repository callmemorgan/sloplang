static Bytes cells;
static size_t width;

void bench_prepare(const uint8_t *data, size_t len) {
    width = (size_t)((const uint8_t *)memchr(data, '\n', len) - data);
    cells = sl_0_joined((Bytes){data, len});
}

int bench_run(int64_t *out) {
    __auto_type result = sl_0_steps(cells, width);
    if (result.tag == 1) {
        out[0] = result.data.p_Ok;
        return 0;
    }
    out[0] = (int64_t)result.data.p_Err.tag;
    if (result.data.p_Err.tag == 3) out[1] = (int64_t)result.data.p_Err.data.p_0_NoPath;
    return 1;
}
