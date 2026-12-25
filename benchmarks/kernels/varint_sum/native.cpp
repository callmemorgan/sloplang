static Bytes input;

void prepare(Bytes data) { input = data; }

bool run(std::int64_t *out) {
    auto total = sum(input);
    if (total) {
        out[0] = static_cast<std::int64_t>(*total);
        return true;
    }
    out[0] = total.error().kind + 1;
    out[1] = static_cast<std::int64_t>(total.error().at);
    return false;
}
