#include <sstream>

static std::vector<std::int32_t> *input;

static void prepare(std::span<const std::uint8_t> data) {
    std::istringstream in(std::string(data.begin(), data.end()));
    input = new std::vector<std::int32_t>;
    for (std::int32_t x; in >> x;) {
        input->push_back(x);
    }
}

static bool run(std::int64_t *out) {
    auto total = sum_even(*input);
    if (total) {
        out[0] = *total;
        return true;
    }
    out[0] = static_cast<std::int64_t>(total.error().row);
    return false;
}
