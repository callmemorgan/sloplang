#include <cstdint>
#include <expected>
#include <optional>
#include <span>
#include <utility>
#include <vector>

using Stack = std::vector<std::int32_t>;

struct Op {
    enum Kind { Push, Add, Sub, Mul, Dup, Swap, Drop } kind;
    std::int32_t value;
};

struct Bad {
    enum Kind { Empty, Underflow, Full, TooBig } kind;
    std::size_t at = 0;
};

// Add, subtract or multiply. The answer must fit in 32 bits.
static std::optional<std::int32_t> calculate(const Op &op, std::int32_t a, std::int32_t b) {
    std::int32_t value;
    bool big = op.kind == Op::Add   ? __builtin_add_overflow(a, b, &value)
               : op.kind == Op::Sub ? __builtin_sub_overflow(a, b, &value)
                                    : __builtin_mul_overflow(a, b, &value);
    if (big) {
        return std::nullopt;
    }
    return value;
}

// Run every operation on a cleared stack that may hold at most limit values.
static std::expected<std::int32_t, Bad> execute(std::span<const Op> ops, Stack &stack,
                                                std::size_t limit) {
    stack.clear();
    for (std::size_t at = 0; at < ops.size(); ++at) {
        const Op &op = ops[at];
        switch (op.kind) {
        case Op::Push:
            if (stack.size() == limit) {
                return std::unexpected(Bad{Bad::Full, at});
            }
            stack.push_back(op.value);
            break;
        case Op::Add:
        case Op::Sub:
        case Op::Mul: {
            if (stack.size() < 2) {
                return std::unexpected(Bad{Bad::Underflow, at});
            }
            std::int32_t b = stack.back();
            stack.pop_back();
            auto value = calculate(op, stack.back(), b);
            if (!value) {
                return std::unexpected(Bad{Bad::TooBig, at});
            }
            stack.back() = *value;
            break;
        }
        case Op::Dup:
            if (stack.empty()) {
                return std::unexpected(Bad{Bad::Underflow, at});
            }
            if (stack.size() == limit) {
                return std::unexpected(Bad{Bad::Full, at});
            }
            stack.push_back(stack.back());
            break;
        case Op::Swap:
            if (stack.size() < 2) {
                return std::unexpected(Bad{Bad::Underflow, at});
            }
            std::swap(stack[stack.size() - 2], stack.back());
            break;
        case Op::Drop:
            if (stack.empty()) {
                return std::unexpected(Bad{Bad::Underflow, at});
            }
            stack.pop_back();
            break;
        }
    }
    if (stack.empty()) {
        return std::unexpected(Bad{Bad::Empty});
    }
    return stack.back();
}

// Program
#include <algorithm>
#include <iostream>
#include <iterator>
#include <string>

std::vector<Op> read(std::istream &in) {
    const std::string names[] = {"push", "add", "sub", "mul", "dup", "swap", "drop"};
    std::vector<Op> ops;
    for (std::string name; in >> name;) {
        Op op{static_cast<Op::Kind>(std::ranges::find(names, name) - names), 0};
        if (op.kind == Op::Push) {
            in >> op.value;
        }
        ops.push_back(op);
    }
    return ops;
}

int main() {
    Stack stack;
    auto value = execute(read(std::cin), stack, 64);
    if (value) {
        std::cout << *value << '\n';
        return 0;
    }
    if (value.error().kind == Bad::Empty) {
        std::cout << "empty stack\n";
        return 1;
    }
    const char *reasons[] = {"", "underflow", "stack full", "overflow"};
    std::cout << reasons[value.error().kind] << " at op " << value.error().at << '\n';
    return 1;
}
