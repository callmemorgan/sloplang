#include "money.hpp"

#include <cstddef>
#include <format>

std::optional<std::uint64_t> read_hundredths(std::string_view field) {
    std::size_t point = field.find('.');
    if (point == 0 || point > 13 || field.size() != point + 3) {
        return std::nullopt;
    }
    std::uint64_t hundredths = 0;
    for (std::size_t i = 0; i < field.size(); ++i) {
        if (i == point) {
            continue;
        }
        char c = field[i];
        if (c < '0' || c > '9') {
            return std::nullopt;
        }
        hundredths = hundredths * 10 + (c - '0');
    }
    return hundredths;
}

std::uint64_t interest(std::uint64_t balance, std::uint64_t rate) {
    std::uint64_t product = balance * rate;
    std::uint64_t cents = product / 10000;
    std::uint64_t rest = product % 10000;
    if (rest > 5000 || (rest == 5000 && cents % 2 == 1)) {
        return cents + 1;
    }
    return cents;
}

std::string show(std::uint64_t cents) { return std::format("{}.{:02}", cents / 100, cents % 100); }
