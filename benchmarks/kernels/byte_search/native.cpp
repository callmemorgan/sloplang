static Bytes needle, text;

static void prepare(Bytes data) {
    std::size_t cut = 0;
    while (data[cut] != '\n') {
        ++cut;
    }
    needle = data.first(cut);
    text = data.subspan(cut + 1);
}

static bool run(std::int64_t *out) {
    auto hits = search(text, needle);
    if (hits) {
        out[0] = static_cast<std::int64_t>(hits->count);
        out[1] = static_cast<std::int64_t>(hits->first);
        out[2] = static_cast<std::int64_t>(hits->last);
        return true;
    }
    out[0] = static_cast<std::int64_t>(hits.error()) + 1;
    return false;
}
