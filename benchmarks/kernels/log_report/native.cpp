#include <span>

static std::string_view input;

static void prepare(std::span<const std::uint8_t> data) {
    input = {reinterpret_cast<const char *>(data.data()), data.size()};
}

static bool run(std::int64_t *out) {
    auto total = report(input);
    if (total) {
        out[0] = static_cast<std::int64_t>(total->lines);
        out[1] = static_cast<std::int64_t>(total->failed);
        out[2] = total->slowest;
        return true;
    }
    out[0] = total.error().kind + 1;
    out[1] = static_cast<std::int64_t>(total.error().line);
    return false;
}
