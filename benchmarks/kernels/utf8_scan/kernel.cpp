#include <cstdint>
#include <expected>
#include <span>

using Bytes = std::span<const std::uint8_t>;

struct Bad {
    enum Kind { Invalid, Truncated } kind;
    std::size_t at;
};

struct Rest {
    std::size_t need;
    std::uint8_t lo, hi;
};

// Tell how many bytes follow a lead byte, and which values the next one may have.
static std::expected<Rest, Bad> lead(std::uint8_t c, std::size_t at) {
    if (c < 194 || c > 244) {
        return std::unexpected(Bad{Bad::Invalid, at});
    }
    std::size_t need = c < 224 ? 1 : c < 240 ? 2 : 3;
    std::uint8_t lo = c == 224 ? 160 : c == 240 ? 144 : 128;
    std::uint8_t hi = c == 237 ? 159 : c == 244 ? 143 : 191;
    return Rest{need, lo, hi};
}

// Count Unicode scalar values. An error tells where the bad sequence starts.
static std::expected<std::size_t, Bad> count(Bytes src) {
    Rest rest{};
    std::size_t start = 0, total = 0;
    for (std::size_t i = 0; i < src.size(); ++i) {
        std::uint8_t c = src[i];
        if (rest.need > 0) {
            if (c < rest.lo || c > rest.hi) {
                return std::unexpected(Bad{Bad::Invalid, start});
            }
            rest = {rest.need - 1, 128, 191};
        } else if (c > 127) {
            auto next = lead(c, i);
            if (!next) {
                return std::unexpected(next.error());
            }
            rest = *next;
            start = i;
        }
        if (rest.need == 0) {
            ++total;
        }
    }
    if (rest.need > 0) {
        return std::unexpected(Bad{Bad::Truncated, start});
    }
    return total;
}

// Program
#include <iostream>
#include <iterator>
#include <vector>

int main() {
    std::vector<std::uint8_t> src(std::istreambuf_iterator<char>(std::cin), {});
    auto total = count(src);
    if (total) {
        std::cout << *total << '\n';
        return 0;
    }
    const char *reasons[] = {"invalid", "truncated"};
    std::cout << reasons[total.error().kind] << " at " << total.error().at << '\n';
    return 1;
}
