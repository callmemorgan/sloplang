#include <sstream>

// Static vectors would add their destructors to the measured code size.
static const std::vector<std::uint32_t> *keys;
static std::vector<Slot> *slots;

static void prepare(std::span<const std::uint8_t> data) {
    std::istringstream in(std::string(data.begin(), data.end()));
    keys = new std::vector(numbers(in));
    slots = new std::vector<Slot>(1024);
}

static bool run(std::int64_t *out) {
    auto summary = tally(*keys, *slots);
    if (summary) {
        out[0] = static_cast<std::int64_t>(summary->distinct);
        out[1] = static_cast<std::int64_t>(summary->most);
        return true;
    }
    out[0] = static_cast<std::int64_t>(summary.error().row);
    return false;
}

// Every build has to leave the same table. The slots have padding, so hash field by field.
extern "C" void bench_check() {
    for (const Slot &slot : *slots) {
        bench_use(&slot.key, sizeof slot.key);
        bench_use(&slot.count, sizeof slot.count);
    }
}
