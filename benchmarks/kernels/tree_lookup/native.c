// The generated C numbers the versions of generic functions. This is parse_nums[u32].
#define parse_nums sl_0G0

static SlopVec fields, nodes;

void bench_prepare(const uint8_t *data, size_t len) {
    fields = parse_nums((Bytes){data, len});
    nodes = sl_0_tree(slop_vec_view(fields));
}

int bench_run(int64_t *out) {
    SlopView queries = slop_vec_slice(slop_vec_view(fields), 4 * nodes.len + 1, fields.len, sizeof(uint32_t));
    __auto_type result = sl_0_total(slop_vec_view(nodes), queries);
    if (result.tag == 1) {
        out[0] = result.data.p_Ok;
        return 0;
    }
    out[0] = (int64_t)result.data.p_Err.f_kind.tag;
    out[1] = (int64_t)result.data.p_Err.f_row;
    return 1;
}
