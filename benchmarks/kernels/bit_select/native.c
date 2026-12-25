// The generated C numbers the versions of generic functions. This is parse_nums[u64].
#define parse_nums sl_0G0

static uint64_t k;
static SlopView words;

void bench_prepare(const uint8_t *data, size_t len) {
    SlopVec fields = parse_nums((Bytes){data, len});
    k = *(const uint64_t *)fields.data;
    words = slop_vec_slice(slop_vec_view(fields), 1, fields.len, sizeof(uint64_t));
}

int bench_run(int64_t *out) {
    __auto_type result = sl_0_nth(words, k);
    if (result.tag == 1) {
        out[0] = (int64_t)result.data.p_Ok;
        return 0;
    }
    out[0] = (int64_t)result.data.p_Err.f_total;
    return 1;
}
