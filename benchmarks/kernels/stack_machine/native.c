static SlopVec input, stack;

void bench_prepare(const uint8_t *data, size_t len) { input = sl_0_read((Bytes){data, len}); }

int bench_run(int64_t *out) {
    __auto_type result = sl_0_execute(slop_vec_view(input), &stack, 64);
    if (result.tag == 1) {
        out[0] = result.data.p_Ok;
        bench_use(stack.data, stack.len * sizeof(int32_t));
        return 0;
    }
    out[0] = result.data.p_Err.tag;
    if (out[0] > 1) {
        out[1] = (int64_t)result.data.p_Err.data.p_0_Underflow;
    }
    return 1;
}
