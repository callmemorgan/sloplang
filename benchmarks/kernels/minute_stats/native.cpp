#include <sstream>

// A static vector would add its destructor to the measured code size.
static const std::vector<Sample> *input;

static void prepare(std::span<const std::uint8_t> data) {
    std::istringstream in(std::string(data.begin(), data.end()));
    input = new std::vector(read(in));
}

static bool run(std::int64_t *out) {
    auto windows = summarize(*input);
    if (windows) {
        out[0] = static_cast<std::int64_t>(windows->size());
        bench_use(windows->data(), windows->size() * sizeof(Window));
        return true;
    }
    out[0] = static_cast<std::int64_t>(windows.error().row);
    return false;
}
