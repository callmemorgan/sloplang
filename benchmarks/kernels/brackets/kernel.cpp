#include <algorithm>
#include <cstdint>
#include <expected>
#include <span>

using Bytes = std::span<const std::uint8_t>;

struct Bad {
    enum Kind { Mismatch, TooDeep, OpenBracket, OpenText } kind;
    std::size_t value;
};

// The top three bits of a bracket tell its pair: 1 for (), 2 for [] and 3 for {}.
static std::uint64_t pair(std::uint8_t c) { return c >> 5; }

// Find the quote that ends the text opened at src[start]. Skip escaped bytes.
static std::expected<std::size_t, Bad> closing(Bytes src, std::size_t start) {
    std::size_t i = start + 1;
    while (i < src.size()) {
        std::uint8_t c = src[i];
        if (c == '"') {
            return i;
        }
        i += c == '\\' ? 2 : 1;
    }
    return std::unexpected(Bad{Bad::OpenText, start});
}

// Find the greatest depth. The stack keeps two bits for each open bracket.
static std::expected<std::size_t, Bad> depth(Bytes src) {
    std::uint64_t stack = 0;
    std::size_t level = 0, deepest = 0;
    for (std::size_t i = 0; i < src.size(); ++i) {
        std::uint8_t c = src[i];
        switch (c) {
        case '"': {
            auto end = closing(src, i);
            if (!end) {
                return end;
            }
            i = *end;
            break;
        }
        case '(':
        case '[':
        case '{':
            if (level == 32) {
                return std::unexpected(Bad{Bad::TooDeep, i});
            }
            stack = stack << 2 | pair(c);
            ++level;
            deepest = std::max(deepest, level);
            break;
        case ')':
        case ']':
        case '}':
            if ((stack & 3) != pair(c)) {
                return std::unexpected(Bad{Bad::Mismatch, i});
            }
            stack >>= 2;
            --level;
            break;
        }
    }
    if (level > 0) {
        return std::unexpected(Bad{Bad::OpenBracket, level});
    }
    return deepest;
}

// Program
#include <iostream>
#include <iterator>
#include <vector>

int main() {
    std::vector<std::uint8_t> src(std::istreambuf_iterator(std::cin), {});
    auto deepest = depth(src);
    if (!deepest) {
        auto [kind, value] = deepest.error();
        if (kind == Bad::OpenBracket) {
            std::cout << value << " left open\n";
        } else {
            const char *reasons[] = {"mismatch", "too deep", "", "open text"};
            std::cout << reasons[kind] << " at " << value << '\n';
        }
        return 1;
    }
    std::cout << *deepest << '\n';
}
