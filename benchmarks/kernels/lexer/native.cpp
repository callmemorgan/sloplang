static Bytes input;

static void prepare(Bytes data) { input = data; }

static bool run(std::int64_t *out) {
    auto counts = scan(input);
    if (counts) {
        out[0] = static_cast<std::int64_t>(counts->names);
        out[1] = static_cast<std::int64_t>(counts->numbers);
        out[2] = static_cast<std::int64_t>(counts->texts);
        out[3] = static_cast<std::int64_t>(counts->marks);
        return true;
    }
    out[0] = counts.error().kind + 1;
    out[1] = static_cast<std::int64_t>(counts.error().at);
    return false;
}
