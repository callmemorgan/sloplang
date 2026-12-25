// The generated C numbers the versions of generic functions. This is parse_nums[i32].
#define parse_nums sl_0G4

static SlopVec input;

void bench_prepare(const uint8_t *data, size_t len) { input = parse_nums((Bytes){data, len}); }

int bench_run(int64_t *out) {
    __auto_type result = sl_0_sum_even(slop_vec_view(input));
    if (result.tag == 1) {
        out[0] = result.data.p_Ok;
        return 0;
    }
    out[0] = (int64_t)result.data.p_Err.f_row;
    return 1;
}
