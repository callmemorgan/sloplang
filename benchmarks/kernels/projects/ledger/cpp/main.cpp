#include "book.hpp"
#include "model.hpp"
#include "parse.hpp"
#include "report.hpp"

#include <cstddef>
#include <expected>
#include <format>
#include <iostream>
#include <iterator>
#include <print>
#include <ranges>
#include <string>
#include <string_view>
#include <utility>

// Put a reason into words.
static std::string describe(const Reason &reason) {
    switch (reason.kind) {
    case Reason::UnknownOperation:
        return "unknown operation";
    case Reason::WrongFieldCount:
        return "wrong number of fields";
    case Reason::BadName:
        return "bad name";
    case Reason::BadAmount:
        return "bad amount";
    case Reason::BadPercentage:
        return "bad percentage";
    case Reason::NameUsed:
        return std::format("name already used: {}", reason.name);
    case Reason::TooManyAccounts:
        return "too many accounts";
    case Reason::UnknownAccount:
        return std::format("unknown account: {}", reason.name);
    case Reason::ClosedAccount:
        return std::format("closed account: {}", reason.name);
    case Reason::SameAccount:
        return "transfer to the same account";
    case Reason::NotEnoughMoney:
        return std::format("not enough money: {}", reason.name);
    case Reason::OverLimit:
        return std::format("balance over the limit: {}", reason.name);
    case Reason::NotEmpty:
        return std::format("balance is not zero: {}", reason.name);
    }
    std::unreachable();
}

// Carry out one line. Empty lines and comments do nothing.
static std::expected<void, Reason> run_line(Book &book, std::string_view line) {
    if (line.empty() || line[0] == '#') {
        return {};
    }
    return read_operation(line).and_then(
        [&](const Operation &operation) { return apply(book, operation); });
}

// Carry out all lines in order. Stop at the first one that fails.
static std::expected<Book, Failure> run(std::string_view src) {
    Book book;
    std::size_t line = 1;
    for (auto text : std::views::split(src, '\n')) {
        auto done = run_line(book, std::string_view(text));
        if (!done) {
            return std::unexpected(Failure{line, done.error()});
        }
        ++line;
    }
    return book;
}

int main() {
    std::string input(std::istreambuf_iterator<char>(std::cin), {});
    auto book = run(input);
    if (!book) {
        std::println("line {}: {}", book.error().line, describe(book.error().reason));
        return 1;
    }
    print_report(*book);
}
