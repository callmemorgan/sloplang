// The generated C numbers the versions of generic functions. This is parse_nums[i64].
#define parse_nums sl_0G0

static SlopVec amounts, buffer;

void bench_prepare(const uint8_t *data, size_t len) { amounts = parse_nums((Bytes){data, len}); }

int bench_run(int64_t *out) {
    __auto_type result = sl_0_format(slop_vec_view(amounts), &buffer, 16);
    bench_use(buffer.data, buffer.len);
    out[0] = (int64_t)buffer.len;
    if (result.tag == 1) return 0;
    out[1] = (int64_t)result.data.p_Err.f_row;
    return 1;
}
