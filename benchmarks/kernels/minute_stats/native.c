static SlopVec input;

void bench_prepare(const uint8_t *data, size_t len) { input = sl_0_read((Bytes){data, len}); }

int bench_run(int64_t *out) {
    __auto_type result = sl_0_summarize(slop_vec_view(input));
    if (result.tag == 1) {
        SlopVec windows = result.data.p_Ok;
        out[0] = (int64_t)windows.len;
        bench_use(windows.data, windows.len * sizeof(ty_0_Window));
        slop_vec_drop(&windows);
        return 0;
    }
    out[0] = (int64_t)result.data.p_Err.f_row;
    return 1;
}
