#include <sstream>

// Static vectors would add their destructors to the measured code size.
static std::vector<std::int64_t> *amounts;
static auto *buffer = new std::vector<std::uint8_t>;

static void prepare(std::span<const std::uint8_t> data) {
    std::istringstream in(std::string(data.begin(), data.end()));
    amounts = new std::vector(read(in));
}

static bool run(std::int64_t *out) {
    auto done = format(*amounts, *buffer, 16);
    bench_use(buffer->data(), buffer->size());
    out[0] = static_cast<std::int64_t>(buffer->size());
    if (!done) {
        out[1] = static_cast<std::int64_t>(done.error().row);
    }
    return done.has_value();
}
