#include <sstream>

// Static vectors would add their destructors to the measured code size.
static const std::vector<Node> *nodes;
static const std::vector<std::uint32_t> *queries;

static void prepare(std::span<const std::uint8_t> data) {
    std::istringstream in(std::string(data.begin(), data.end()));
    nodes = new std::vector(tree(in));
    queries = new std::vector(numbers(in));
}

static bool run(std::int64_t *out) {
    auto sum = total(*nodes, *queries);
    if (sum) {
        out[0] = *sum;
        return true;
    }
    out[0] = sum.error().kind + 1;
    out[1] = static_cast<std::int64_t>(sum.error().row);
    return false;
}
