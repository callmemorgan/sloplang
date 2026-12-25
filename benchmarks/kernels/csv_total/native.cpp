static Bytes input;
static std::size_t column;

static void prepare(Bytes data) {
    std::size_t cut = 0;
    while (data[cut] != '\n') {
        ++cut;
    }
    column = std::stoull(std::string(data.begin(), data.begin() + cut));
    input = data.subspan(cut + 1);
}

static bool run(std::int64_t *out) {
    auto sum = total(input, column);
    if (sum) {
        out[0] = static_cast<std::int64_t>(*sum);
        return true;
    }
    out[0] = sum.error().kind + 1;
    out[1] = static_cast<std::int64_t>(sum.error().row);
    return false;
}
