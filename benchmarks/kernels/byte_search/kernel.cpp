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
#include <iostream>
#include <iterator>
#include <string>
#include <vector>

int main() {
    std::string line;
    std::getline(std::cin, line);
    std::vector<std::uint8_t> needle(line.begin(), line.end());
    std::vector<std::uint8_t> text(std::istreambuf_iterator(std::cin), {});
    auto hits = search(text, needle);
    if (!hits) {
        std::cout << (hits.error() == Bad::EmptyNeedle ? "empty needle\n" : "missing\n");
        return 1;
    }
    std::cout << hits->count << ' ' << hits->first << ' ' << hits->last << '\n';
}
