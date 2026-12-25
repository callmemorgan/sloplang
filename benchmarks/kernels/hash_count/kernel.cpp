#include <algorithm>
#include <cstdint>
#include <expected>
#include <optional>
#include <span>

// A slot is empty while its count is 0.
struct Slot {
    std::uint32_t key;
    std::size_t count;
};

struct Summary {
    std::size_t distinct, most;
};

struct Full {
    std::size_t row;
};

// Find a key or the empty slot where it belongs, unless the table is full.
static std::optional<std::size_t> probe(std::span<const Slot> slots, std::uint32_t key) {
    auto start = static_cast<std::uint32_t>(key * 2654435769ull) >> 16;
    for (std::size_t step = 0; step < slots.size(); ++step) {
        std::size_t at = (start + step) & (slots.size() - 1);
        const Slot &slot = slots[at];
        if (slot.count == 0 || slot.key == key) {
            return at;
        }
    }
    return std::nullopt;
}

// Count each key. The length of the table must be a power of two.
static std::expected<Summary, Full> tally(std::span<const std::uint32_t> keys,
                                          std::span<Slot> slots) {
    for (Slot &slot : slots) {
        slot = {};
    }
    std::size_t distinct = 0, most = 0;
    for (std::size_t row = 0; row < keys.size(); ++row) {
        std::uint32_t key = keys[row];
        auto at = probe(slots, key);
        if (!at) {
            return std::unexpected(Full{row});
        }
        std::size_t count = slots[*at].count + 1;
        slots[*at] = {key, count};
        if (count == 1) {
            ++distinct;
        }
        most = std::max(most, count);
    }
    return Summary{distinct, most};
}

// Program
#include <iostream>
#include <iterator>
#include <vector>

std::vector<std::uint32_t> numbers(std::istream &in) {
    return {std::istream_iterator<std::uint32_t>(in), {}};
}

int main() {
    std::vector<Slot> slots(1024);
    auto summary = tally(numbers(std::cin), slots);
    if (!summary) {
        std::cout << "table full at key " << summary.error().row << '\n';
        return 1;
    }
    std::cout << summary->distinct << ' ' << summary->most << '\n';
}
