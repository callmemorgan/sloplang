#include <sstream>

static std::uint64_t k;
static std::vector<std::uint64_t> *words;

static void prepare(std::span<const std::uint8_t> data) {
    std::istringstream in(std::string(data.begin(), data.end()));
    in >> k;
    words = new std::vector<std::uint64_t>(std::istream_iterator<std::uint64_t>(in), {});
}

static bool run(std::int64_t *out) {
    auto position = nth(*words, k);
    if (position) {
        out[0] = static_cast<std::int64_t>(*position);
        return true;
    }
    out[0] = static_cast<std::int64_t>(position.error().total);
    return false;
}
