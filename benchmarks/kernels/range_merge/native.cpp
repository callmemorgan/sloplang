#include <sstream>

static std::vector<Interval> *input;

static void prepare(std::span<const std::uint8_t> data) {
    std::istringstream in(std::string(data.begin(), data.end()));
    input = new std::vector<Interval>;
    for (Interval x; in >> x.lo >> x.hi;) {
        input->push_back(x);
    }
}

static bool run(std::int64_t *out) {
    auto merged = merge(*input);
    if (merged) {
        out[0] = static_cast<std::int64_t>(merged->size());
        bench_use(merged->data(), merged->size() * sizeof(Interval));
        return true;
    }
    out[0] = merged.error().kind + 1;
    out[1] = static_cast<std::int64_t>(merged.error().row);
    return false;
}
