#include <cstdint>
#include <expected>
#include <span>
#include <vector>

using Bytes = std::span<const std::uint8_t>;

struct Full {
    std::size_t at;
};

// Return 0 to copy a byte, u to write it as \u00XX, or the letter that follows a backslash.
static std::uint8_t classify(std::uint8_t c) {
    switch (c) {
    case '"':
    case '\\':
        return c;
    case '\n':
        return 'n';
    case '\t':
        return 't';
    case '\r':
        return 'r';
    default:
        return c < 32 ? 'u' : 0;
    }
}

// Escape text for a JSON string. The buffer never holds more than limit bytes.
static std::expected<std::size_t, Full> escape(Bytes text, std::vector<std::uint8_t> &buffer,
                                               std::size_t limit) {
    constexpr char digits[] = "0123456789abcdef";
    buffer.clear();
    for (std::size_t at = 0; at < text.size(); ++at) {
        std::uint8_t c = text[at];
        std::uint8_t kind = classify(c);
        if (kind == 0) {
            if (buffer.size() >= limit) {
                return std::unexpected(Full{at});
            }
            buffer.push_back(c);
        } else {
            std::size_t size = kind == 'u' ? 6 : 2;
            if (buffer.size() + size > limit) {
                return std::unexpected(Full{at});
            }
            buffer.push_back('\\');
            buffer.push_back(kind);
            if (kind == 'u') {
                buffer.push_back('0');
                buffer.push_back('0');
                buffer.push_back(digits[c >> 4]);
                buffer.push_back(digits[c & 15]);
            }
        }
    }
    return buffer.size();
}

// Program
#include <iostream>
#include <iterator>
#include <string>

int main() {
    std::string limit;
    std::getline(std::cin, limit);
    std::vector<std::uint8_t> text(std::istreambuf_iterator<char>(std::cin), {});
    std::vector<std::uint8_t> buffer;
    auto size = escape(text, buffer, std::stoull(limit));
    if (!size) {
        std::cout << "full at " << size.error().at << '\n';
        return 1;
    }
    std::cout.write(reinterpret_cast<const char *>(buffer.data()), *size) << '\n';
}
