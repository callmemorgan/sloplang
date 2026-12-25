#include <sstream>

static std::vector<Order> *input;

static void prepare(std::span<const std::uint8_t> data) {
    std::istringstream in(std::string(data.begin(), data.end()));
    input = new std::vector<Order>;
    for (Order order; in >> order.quantity >> order.price >> order.discount;) {
        input->push_back(order);
    }
}

static bool run(std::int64_t *out) {
    auto sum = total(*input);
    if (sum) {
        out[0] = *sum;
        return true;
    }
    out[0] = static_cast<std::int64_t>(sum.error().reason) + 1;
    out[1] = static_cast<std::int64_t>(sum.error().row);
    return false;
}
