#include <cstdint>
#include <expected>
#include <span>

using Bytes = std::span<const std::uint8_t>;

enum class Token { Name, Number, Text, Symbol, End };

struct Bad {
    enum Kind { BadByte, OpenText } kind;
    std::size_t at;
};

struct Counts {
    std::size_t names, numbers, texts, marks;
};

// Check whether a name can contain this byte. Names cannot start with a digit.
static bool word(std::uint8_t c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_';
}

// Skip blanks and comments. Then move past one token and return its kind.
static std::expected<Token, Bad> next(Bytes src, std::size_t &at) {
    while (at < src.size()) {
        std::size_t start = at;
        std::uint8_t c = src[at++];
        if (c == ' ' || c == '\t' || c == '\n' || c == '\r') {
            continue;
        }
        if (c == '/' && at < src.size() && src[at] == '/') {
            while (at < src.size() && src[at] != '\n') {
                ++at;
            }
            continue;
        }
        if (c >= '0' && c <= '9') {
            while (at < src.size() && src[at] >= '0' && src[at] <= '9') {
                ++at;
            }
            return Token::Number;
        }
        if (word(c)) {
            while (at < src.size() && word(src[at])) {
                ++at;
            }
            return Token::Name;
        }
        if (c == '"') {
            while (at < src.size() && src[at] != '"') {
                at += src[at] == '\\' ? 2 : 1;
            }
            if (at >= src.size()) {
                return std::unexpected(Bad{Bad::OpenText, start});
            }
            ++at;
            return Token::Text;
        }
        if (c == '!' || c == '&' || (c >= '(' && c <= '/') || (c >= ':' && c <= '>') || c == '[' ||
            c == ']' || (c >= '{' && c <= '}')) {
            return Token::Symbol;
        }
        return std::unexpected(Bad{Bad::BadByte, start});
    }
    return Token::End;
}

// Count the tokens of each kind until the input ends.
static std::expected<Counts, Bad> scan(Bytes src) {
    std::size_t at = 0;
    Counts counts{};
    while (true) {
        auto token = next(src, at);
        if (!token) {
            return std::unexpected(token.error());
        }
        switch (*token) {
        case Token::Name:
            ++counts.names;
            break;
        case Token::Number:
            ++counts.numbers;
            break;
        case Token::Text:
            ++counts.texts;
            break;
        case Token::Symbol:
            ++counts.marks;
            break;
        case Token::End:
            return counts;
        }
    }
}

// Program
#include <iostream>
#include <iterator>
#include <vector>

int main() {
    std::vector<std::uint8_t> src(std::istreambuf_iterator<char>(std::cin), {});
    auto counts = scan(src);
    if (counts) {
        std::cout << counts->names << ' ' << counts->numbers << ' ' << counts->texts << ' '
                  << counts->marks << '\n';
        return 0;
    }
    const char *reasons[] = {"bad byte", "open text"};
    std::cout << reasons[counts.error().kind] << " at " << counts.error().at << '\n';
    return 1;
}
