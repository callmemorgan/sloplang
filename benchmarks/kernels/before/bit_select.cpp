#include <cstdint>
#include <expected>
#include <span>

struct TooFew {
    std::uint64_t total;
};

// Count the set bits. The constants repeat the bytes 0x55, 0x33, 0x0F and 0x01.
static std::uint64_t ones(std::uint64_t word) {
    std::uint64_t pairs = word - ((word >> 1) & 6148914691236517205);
    std::uint64_t fours = (pairs & 3689348814741910323) + ((pairs >> 2) & 3689348814741910323);
    std::uint64_t bytes = (fours + (fours >> 4)) & 1085102592571150095;
    __builtin_mul_overflow(bytes, 72340172838076673u, &bytes);
    return bytes >> 56;
}

// Find the position of set bit k. Both count from zero, starting at the lowest bit.
static std::expected<std::uint64_t, TooFew> nth(std::span<const std::uint64_t> words,
                                                std::uint64_t k) {
    std::uint64_t total = 0;
    for (std::size_t index = 0; index < words.size(); ++index) {
        std::uint64_t word = words[index];
        std::uint64_t next = total + ones(word);
        if (k < next) {
            for (std::uint64_t i = total; i < k; ++i) {
                word &= word - 1;
            }
            return 64 * index + ones(~word & (word - 1));
        }
        total = next;
    }
    return std::unexpected(TooFew{total});
}

// Program
#include <iostream>
#include <iterator>
#include <vector>

int main() {
    std::uint64_t k;
    std::cin >> k;
    std::vector<std::uint64_t> words(std::istream_iterator<std::uint64_t>(std::cin), {});
    auto position = nth(words, k);
    if (!position) {
        std::cout << "only " << position.error().total << " bits\n";
        return 1;
    }
    std::cout << *position << '\n';
}
