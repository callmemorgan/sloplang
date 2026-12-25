#include <cstdint>
#include <expected>
#include <span>

struct Overflow {
    std::size_t row;
};

// Add the even numbers. An error carries the row that overflowed the total.
static std::expected<std::int32_t, Overflow> sum_even(std::span<const std::int32_t> xs) {
    std::int32_t total = 0;
    for (std::size_t row = 0; row < xs.size(); ++row) {
        std::int32_t x = xs[row];
        if (x % 2 == 0 && __builtin_add_overflow(total, x, &total)) {
            return std::unexpected(Overflow{row});
        }
    }
    return total;
}

// Program
#include <iostream>
#include <vector>

int main() {
    std::vector<std::int32_t> xs;
    for (std::int32_t x; std::cin >> x;) {
        xs.push_back(x);
    }
    auto total = sum_even(xs);
    if (!total) {
        std::cout << "overflow at row " << total.error().row << '\n';
        return 1;
    }
    std::cout << *total << '\n';
}
