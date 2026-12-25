static Bytes input;

static void prepare(Bytes data) { input = data; }

static bool run(std::int64_t *out) {
    auto deepest = depth(input);
    if (deepest) {
        out[0] = static_cast<std::int64_t>(*deepest);
        return true;
    }
    out[0] = deepest.error().kind + 1;
    out[1] = static_cast<std::int64_t>(deepest.error().value);
    return false;
}
