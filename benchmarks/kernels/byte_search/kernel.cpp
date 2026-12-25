#include <cstdint>
#include <expected>
#include <span>

using Bytes = std::span<const std::uint8_t>;

struct Hits {
    std::size_t count, first, last;
};

enum class Bad { EmptyNeedle, Missing };

// Compare the needle with the text at one position.
static bool matches(Bytes text, Bytes needle, std::size_t at) {
    for (std::size_t i = 0; i < needle.size(); ++i) {
        if (text[at + i] != needle[i]) {
            return false;
        }
    }
    return true;
}

// Search from left to right. Occurrences never overlap.
static std::expected<Hits, Bad> search(Bytes text, Bytes needle) {
    if (needle.empty()) {
        return std::unexpected(Bad::EmptyNeedle);
    }
    std::size_t count = 0, first = 0, last = 0, at = 0;
    while (at + needle.size() <= text.size()) {
        if (matches(text, needle, at)) {
            if (count == 0) {
                first = at;
            }
            last = at;
            ++count;
            at += needle.size();
        } else {
            ++at;
        }
    }
    if (count == 0) {
        return std::unexpected(Bad::Missing);
    }
    return Hits{count, first, last};
}

// Program
#include <algorithm>
#include <iostream>
#include <iterator>
#include <vector>

int main() {
    std::vector<std::uint8_t> src(std::istreambuf_iterator<char>(std::cin), {});
    auto cut = std::ranges::find(src, '\n');
    Bytes needle(src.begin(), cut);
    Bytes text(cut == src.end() ? cut : cut + 1, src.end());
    auto hits = search(text, needle);
    if (hits) {
        std::cout << hits->count << ' ' << hits->first << ' ' << hits->last << '\n';
        return 0;
    }
    std::cout << (hits.error() == Bad::EmptyNeedle ? "empty needle" : "missing") << '\n';
    return 1;
}
