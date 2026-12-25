#include <cstdint>
#include <expected>
#include <optional>
#include <span>

using Bytes = std::span<const std::uint8_t>;

struct Bad {
    enum Kind { MissingColumn, BadNumber, TooBig, OpenQuote } kind;
    std::size_t row;
};

enum class State { Start, Plain, Quoted, Closed };

// Append one decimal digit.
static std::optional<std::uint64_t> extend(std::uint64_t n, std::uint8_t digit) {
    if (__builtin_mul_overflow(n, 10, &n) || __builtin_add_overflow(n, digit, &n)) {
        return std::nullopt;
    }
    return n;
}

// Add the number from a finished field.
static std::expected<std::uint64_t, Bad> add(std::uint64_t sum, std::uint64_t n, bool empty,
                                             std::size_t row) {
    if (empty) {
        return std::unexpected(Bad{Bad::BadNumber, row});
    }
    if (__builtin_add_overflow(sum, n, &sum)) {
        return std::unexpected(Bad{Bad::TooBig, row});
    }
    return sum;
}

// Sum one column. An error carries the row of the first mistake.
static std::expected<std::uint64_t, Bad> total(Bytes src, std::size_t column) {
    std::uint64_t sum = 0, n = 0;
    bool empty = true;
    State state = State::Start;
    std::size_t field = 0, row = 0;
    for (std::uint8_t c : src) {
        if (state != State::Quoted && (c == ',' || c == '\n')) {
            if (field == column) {
                auto next = add(sum, n, empty, row);
                if (!next) {
                    return next;
                }
                sum = *next;
                n = 0;
                empty = true;
            }
            state = State::Start;
            if (c == ',') {
                ++field;
            } else if (field < column) {
                return std::unexpected(Bad{Bad::MissingColumn, row});
            } else {
                field = 0;
                ++row;
            }
        } else if (state == State::Start && c == '"') {
            state = State::Quoted;
        } else if (state == State::Quoted && c == '"') {
            state = State::Closed;
        } else {
            if (field == column) {
                if (state == State::Closed || c < '0' || c > '9') {
                    return std::unexpected(Bad{Bad::BadNumber, row});
                }
                auto next = extend(n, c - '0');
                if (!next) {
                    return std::unexpected(Bad{Bad::TooBig, row});
                }
                n = *next;
                empty = false;
            }
            if (state == State::Closed && c == '"') {
                state = State::Quoted;
            } else if (state != State::Quoted) {
                state = State::Plain;
            }
        }
    }
    if (state == State::Quoted) {
        return std::unexpected(Bad{Bad::OpenQuote, row});
    }
    if (field == 0 && state == State::Start) {
        return sum;
    }
    if (field < column) {
        return std::unexpected(Bad{Bad::MissingColumn, row});
    }
    return field == column ? add(sum, n, empty, row) : sum;
}

// Program
#include <iostream>
#include <iterator>
#include <string>
#include <vector>

int main() {
    std::string column;
    std::getline(std::cin, column);
    std::vector<std::uint8_t> src(std::istreambuf_iterator<char>(std::cin), {});
    auto sum = total(src, std::stoull(column));
    if (sum) {
        std::cout << *sum << '\n';
        return 0;
    }
    const char *reasons[] = {"missing column", "bad number", "too big", "open quote"};
    std::cout << reasons[sum.error().kind] << " at row " << sum.error().row << '\n';
    return 1;
}
