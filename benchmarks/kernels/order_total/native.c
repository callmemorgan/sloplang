static SlopVec input;

void bench_prepare(const uint8_t *data, size_t len) { input = sl_0_read((Bytes){data, len}); }

int bench_run(int64_t *out) {
    __auto_type result = sl_0_total(slop_vec_view(input));
    if (result.tag == 1) {
        out[0] = result.data.p_Ok;
        return 0;
    }
    out[0] = result.data.p_Err.f_reason.tag;
    out[1] = (int64_t)result.data.p_Err.f_row;
    return 1;
}
