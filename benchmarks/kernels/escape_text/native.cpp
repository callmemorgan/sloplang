#include <algorithm>
#include <string>

static Bytes input;
static std::size_t limit;
// A static vector would add its destructor to the measured code size.
static auto *buffer = new std::vector<std::uint8_t>;

static void prepare(Bytes data) {
    auto cut = std::ranges::find(data, '\n');
    limit = std::stoull(std::string(data.begin(), cut));
    input = {cut + 1, data.end()};
}

static bool run(std::int64_t *out) {
    auto size = escape(input, *buffer, limit);
    bench_use(buffer->data(), buffer->size());
    if (size) {
        out[0] = static_cast<std::int64_t>(*size);
        return true;
    }
    out[0] = static_cast<std::int64_t>(size.error().at);
    return false;
}
