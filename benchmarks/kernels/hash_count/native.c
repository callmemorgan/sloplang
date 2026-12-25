// The generated C numbers the versions of generic functions. This is parse_nums[u32].
#define parse_nums sl_0G1

static SlopVec keys, slots;

void bench_prepare(const uint8_t *data, size_t len) {
    keys = parse_nums((Bytes){data, len});
    slots = sl_0_table();
}

int bench_run(int64_t *out) {
    __auto_type result = sl_0_tally(slop_vec_view(keys), &slots);
    if (result.tag == 1) {
        out[0] = (int64_t)result.data.p_Ok.f_distinct;
        out[1] = (int64_t)result.data.p_Ok.f_most;
        return 0;
    }
    out[0] = (int64_t)result.data.p_Err.f_row;
    return 1;
}

// Every build has to leave the same table. The slots have padding, so hash field by field.
void bench_check(void) {
    for (size_t i = 0; i < slots.len; ++i) {
        ty_0_Slot *slot = (ty_0_Slot *)slots.data + i;
        bench_use(&slot->f_key, sizeof slot->f_key);
        bench_use(&slot->f_count, sizeof slot->f_count);
    }
}
