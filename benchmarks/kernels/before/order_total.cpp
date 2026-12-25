#include <cstdint>
#include <expected>
#include <span>

struct Order {
    std::uint32_t quantity, price, discount;
};

enum class Reason { NoQuantity, TooLarge, BadDiscount, Full };

struct Rejected {
    std::size_t row;
    Reason reason;
};

// Reject an order without a quantity.
static std::expected<Order, Reason> check(Order order) {
    if (order.quantity == 0) {
        return std::unexpected(Reason::NoQuantity);
    }
    return order;
}

// Work out the price of one order and take off the discount.
static std::expected<std::uint32_t, Reason> charge(Order order) {
    std::uint32_t cost;
    if (__builtin_mul_overflow(order.quantity, order.price, &cost)) {
        return std::unexpected(Reason::TooLarge);
    }
    if (__builtin_sub_overflow(cost, order.discount, &cost)) {
        return std::unexpected(Reason::BadDiscount);
    }
    return cost;
}

// Add up all charges. An error carries the first bad row.
static std::expected<std::uint32_t, Rejected> total(std::span<const Order> orders) {
    std::uint32_t sum = 0;
    for (std::size_t row = 0; row < orders.size(); ++row) {
        auto cost = check(orders[row]).and_then(charge);
        if (!cost) {
            return std::unexpected(Rejected{row, cost.error()});
        }
        if (__builtin_add_overflow(sum, *cost, &sum)) {
            return std::unexpected(Rejected{row, Reason::Full});
        }
    }
    return sum;
}

// Program
#include <iostream>
#include <vector>

int main() {
    std::vector<Order> orders;
    for (Order order; std::cin >> order.quantity >> order.price >> order.discount;) {
        orders.push_back(order);
    }
    auto sum = total(orders);
    if (sum) {
        std::cout << *sum << '\n';
        return 0;
    }
    const char *reasons[] = {"no quantity", "too large", "bad discount", "full"};
    auto [row, reason] = sum.error();
    std::cout << "row " << row << ": " << reasons[static_cast<int>(reason)] << '\n';
    return 1;
}
