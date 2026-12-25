// Static vectors would add their destructors to the measured code size.
static const std::vector<std::uint32_t> *keys, *queries;

static void prepare(std::span<const std::uint8_t> data) {
    std::istringstream in(std::string(data.begin(), data.end()));
    keys = new std::vector(numbers(in));
    queries = new std::vector(numbers(in));
}

static bool run(std::int64_t *out) {
    auto total = join(*keys, *queries);
    if (total) {
        out[0] = static_cast<std::int64_t>(*total);
        return true;
    }
    out[0] = static_cast<std::int64_t>(total.error().row);
    return false;
}
