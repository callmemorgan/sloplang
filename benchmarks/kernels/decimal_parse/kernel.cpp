#include <cstdint>
#include <expected>
#include <optional>
#include <span>

using Bytes = std::span<const std::uint8_t>;

struct Bad {
    enum Kind { Empty, BadDigit, TooBig } kind;
    std::size_t at;
};

// Extend a negative total by one digit, so the smallest value also fits.
static std::optional<std::int64_t> extend(std::int64_t n, std::uint8_t digit) {
    if (__builtin_mul_overflow(n, 10, &n) || __builtin_sub_overflow(n, digit, &n)) {
        return std::nullopt;
    }
    return n;
}

// Parse src[lo..hi] as a signed decimal. Errors carry a byte offset.
static std::expected<std::int64_t, Bad> number(Bytes src, std::size_t lo, std::size_t hi) {
    bool minus = lo < hi && src[lo] == '-';
    std::size_t start = minus ? lo + 1 : lo;
    if (start == hi) {
        return std::unexpected(Bad{Bad::Empty, lo});
    }
    std::int64_t n = 0;
    for (std::size_t i = start; i < hi; ++i) {
        std::uint8_t c = src[i];
        if (c < '0' || c > '9') {
            return std::unexpected(Bad{Bad::BadDigit, i});
        }
        auto next = extend(n, c - '0');
        if (!next) {
            return std::unexpected(Bad{Bad::TooBig, lo});
        }
        n = *next;
    }
    if (minus) {
        return n;
    }
    if (n == INT64_MIN) {
        return std::unexpected(Bad{Bad::TooBig, lo});
    }
    return -n;
}

// Add one number per line. The last newline is optional.
static std::expected<std::int64_t, Bad> sum(Bytes src) {
    std::int64_t total = 0;
    std::size_t lo = 0;
    while (lo < src.size()) {
        std::size_t hi = lo;
        while (hi < src.size() && src[hi] != '\n') {
            ++hi;
        }
        auto n = number(src, lo, hi);
        if (!n) {
            return n;
        }
        if (__builtin_add_overflow(total, *n, &total)) {
            return std::unexpected(Bad{Bad::TooBig, lo});
        }
        lo = hi + 1;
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
    const char *reasons[] = {"empty number", "bad digit", "too big"};
    std::cout << reasons[total.error().kind] << " at " << total.error().at << '\n';
    return 1;
}
