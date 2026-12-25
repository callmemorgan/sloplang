#include <sstream>

// Static vectors would add their destructors to the measured code size.
static const std::vector<Op> *input;
static Stack *stack;

static void prepare(std::span<const std::uint8_t> data) {
    std::istringstream in(std::string(data.begin(), data.end()));
    input = new std::vector(read(in));
    stack = new Stack;
}

static bool run(std::int64_t *out) {
    auto value = execute(*input, *stack, 64);
    if (value) {
        out[0] = *value;
        bench_use(stack->data(), stack->size() * sizeof(std::int32_t));
        return true;
    }
    out[0] = value.error().kind + 1;
    out[1] = static_cast<std::int64_t>(value.error().at);
    return false;
}
