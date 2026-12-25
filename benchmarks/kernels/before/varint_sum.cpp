#include <cstdint>
#include <expected>
#include <span>

using Bytes = std::span<const std::uint8_t>;

struct Bad {
    enum Kind { Truncated, TooLong } kind;
    std::size_t at;
};

// Read one number, low seven bits first, and move past it.
static std::expected<std::uint64_t, Bad> decode(Bytes src, std::size_t &at) {
    std::size_t start = at;
    std::uint64_t value = 0;
    for (int shift = 0; at < src.size(); shift += 7) {
        std::uint64_t b = src[at++];
        if (shift == 63 && b > 1) {
            return std::unexpected(Bad{Bad::TooLong, start});
        }
        value |= (b & 127) << shift;
        if (b < 128) {
            return value;
        }
    }
    return std::unexpected(Bad{Bad::Truncated, start});
}

// Add every number. The total wraps at 64 bits.
static std::expected<std::uint64_t, Bad> sum(Bytes src) {
    std::uint64_t total = 0;
    std::size_t at = 0;
    while (at < src.size()) {
        auto value = decode(src, at);
        if (!value) {
            return value;
        }
        __builtin_add_overflow(total, *value, &total);
    }
    return total;
}

// Program
#include <iostream>
#include <iterator>
#include <vector>

int main() {
    std::vector<std::uint8_t> src(std::istreambuf_iterator<char>(std::cin), {});
    auto total = sum(src);
    if (total) {
        std::cout << *total << '\n';
        return 0;
    }
    const char *reasons[] = {"truncated", "too long"};
    std::cout << reasons[total.error().kind] << " at " << total.error().at << '\n';
    return 1;
}
