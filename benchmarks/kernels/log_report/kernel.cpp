#include <algorithm>
#include <cstdint>
#include <expected>
#include <optional>
#include <string_view>

enum class Level { Info, Warn, Error };

struct Bad {
    enum Kind { BadLevel, BadStatus, BadDuration, BadPath } kind;
    std::size_t line;
};

struct Report {
    std::size_t lines, failed;
    std::uint32_t slowest;
};

// Read a level, then step over the space after it.
static std::optional<Level> severity(std::string_view src, std::size_t &at) {
    std::string_view rest = src.substr(at);
    if (rest.starts_with("INFO ")) {
        at += 5;
        return Level::Info;
    }
    if (rest.starts_with("WARN ")) {
        at += 5;
        return Level::Warn;
    }
    if (rest.starts_with("ERROR ")) {
        at += 6;
        return Level::Error;
    }
    return std::nullopt;
}

// Read a number that fits in 32 bits, then step over the space after it.
static std::optional<std::uint32_t> number(std::string_view src, std::size_t &at) {
    std::size_t start = at;
    std::uint64_t n = 0;
    while (at < src.size() && src[at] >= '0' && src[at] <= '9') {
        n = n * 10 + (src[at] - '0');
        if (n > UINT32_MAX) {
            return std::nullopt;
        }
        ++at;
    }
    if (at == start || at == src.size() || src[at] != ' ') {
        return std::nullopt;
    }
    ++at;
    return static_cast<std::uint32_t>(n);
}

// Each line holds a level, a status, a duration and a path. The last newline is optional.
static std::expected<Report, Bad> report(std::string_view src) {
    std::size_t lines = 0, failed = 0;
    std::uint32_t slowest = 0;
    std::size_t at = 0;
    while (at < src.size()) {
        auto level = severity(src, at);
        if (!level) {
            return std::unexpected(Bad{Bad::BadLevel, lines});
        }
        std::size_t start = at;
        auto status = number(src, at);
        if (!status || at - start != 4) {
            return std::unexpected(Bad{Bad::BadStatus, lines});
        }
        auto duration = number(src, at);
        if (!duration) {
            return std::unexpected(Bad{Bad::BadDuration, lines});
        }
        if (at == src.size() || src[at] == ' ' || src[at] == '\n') {
            return std::unexpected(Bad{Bad::BadPath, lines});
        }
        while (at < src.size() && src[at] != '\n') {
            ++at;
        }
        ++at;
        ++lines;
        if (*level == Level::Error || (*status >= 500 && *status <= 599)) {
            ++failed;
        }
        slowest = std::max(slowest, *duration);
    }
    return Report{lines, failed, slowest};
}

// Program
#include <iostream>
#include <iterator>
#include <string>

int main() {
    std::string src(std::istreambuf_iterator<char>(std::cin), {});
    auto total = report(src);
    if (!total) {
        const char *fields[] = {"level", "status", "duration", "path"};
        std::cout << "bad " << fields[total.error().kind] << " on line " << total.error().line
                  << '\n';
        return 1;
    }
    std::cout << total->lines << ' ' << total->failed << ' ' << total->slowest << '\n';
}
