static SlopVec input;

void bench_prepare(const uint8_t *data, size_t len) { input = sl_0_read((Bytes){data, len}); }

int bench_run(int64_t *out) {
    __auto_type result = sl_0_merge(slop_vec_view(input));
    if (result.tag == 1) {
        SlopVec merged = result.data.p_Ok;
        out[0] = (int64_t)merged.len;
        bench_use(merged.data, merged.len * sizeof(ty_0_Interval));
        slop_vec_drop(&merged);
        return 0;
    }
    out[0] = result.data.p_Err.tag;
    out[1] = (int64_t)result.data.p_Err.data.p_0_Reversed;
    return 1;
}
