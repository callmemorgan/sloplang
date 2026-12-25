// The generated C numbers the versions of generic functions. This is parse_nums[u32].
#define parse_nums sl_0G0

static SlopVec keys, queries;

void bench_prepare(const uint8_t *data, size_t len) {
    size_t cut = (size_t)((const uint8_t *)memchr(data, '\n', len) - data);
    keys = parse_nums((Bytes){data, cut});
    queries = parse_nums((Bytes){data + cut, len - cut});
}

int bench_run(int64_t *out) {
    __auto_type result = sl_0_join(slop_vec_view(keys), slop_vec_view(queries));
    if (result.tag == 1) {
        out[0] = (int64_t)result.data.p_Ok;
        return 0;
    }
    out[0] = (int64_t)result.data.p_Err.f_row;
    return 1;
}
