#include <cstdint>
#include <expected>
#include <span>
#include <vector>

struct TooWide {
    std::size_t row;
};

// Count the characters of an amount. Every three digits add a comma or the point.
static std::size_t measure(std::int64_t cents) {
    std::size_t digits = 3;
    for (std::int64_t rest = cents / 1000; rest != 0; rest /= 10) {
        ++digits;
    }
    return digits + digits / 3 + (cents < 0);
}

// Append one amount, such as -1,234,567.05.
static void put(std::vector<std::uint8_t> &buffer, std::int64_t cents) {
    std::uint64_t n = cents;
    if (cents < 0) {
        n = ~n + 1;
        buffer.push_back('-');
    }
    std::size_t digits = 3;
    std::uint64_t place = 100;
    while (place <= n / 10) {
        ++digits;
        place *= 10;
    }
    while (digits > 0) {
        --digits;
        buffer.push_back('0' + n / place);
        if (digits == 2) {
            buffer.push_back('.');
        } else if (digits % 3 == 2) {
            buffer.push_back(',');
        }
        n %= place;
        place /= 10;
    }
}

// Write one right-aligned line per amount, padded with spaces to the width.
static std::expected<void, TooWide> format(std::span<const std::int64_t> amounts,
                                           std::vector<std::uint8_t> &buffer, std::size_t width) {
    buffer.clear();
    for (std::size_t row = 0; row < amounts.size(); ++row) {
        std::int64_t cents = amounts[row];
        std::size_t size = measure(cents);
        if (size > width) {
            return std::unexpected(TooWide{row});
        }
        buffer.resize(buffer.size() + width - size, ' ');
        put(buffer, cents);
        buffer.push_back('\n');
    }
    return {};
}

// Program
#include <iostream>
#include <iterator>

static std::vector<std::int64_t> read(std::istream &in) {
    return {std::istream_iterator<std::int64_t>(in), {}};
}

int main() {
    auto amounts = read(std::cin);
    std::vector<std::uint8_t> buffer;
    auto done = format(amounts, buffer, 16);
    if (!done) {
        std::cout << "too wide at row " << done.error().row << '\n';
        return 1;
    }
    std::cout.write(reinterpret_cast<const char *>(buffer.data()), buffer.size());
}
