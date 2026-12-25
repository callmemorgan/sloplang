#include "parse.hpp"

#include "money.hpp"

#include <algorithm>
#include <cstdint>
#include <ranges>
#include <vector>

using Fields = std::vector<std::string_view>;

static Fields split(std::string_view line) {
    Fields fields;
    for (auto field : std::views::split(line, ' ')) {
        fields.emplace_back(field);
    }
    return fields;
}

// A name has 1 to 12 lowercase letters.
static std::expected<std::string_view, Reason> read_name(std::string_view field) {
    auto is_lowercase = [](char c) { return c >= 'a' && c <= 'z'; };
    if (field.empty() || field.size() > 12 || !std::ranges::all_of(field, is_lowercase)) {
        return std::unexpected(Reason{Reason::BadName});
    }
    return field;
}

// An amount is at least one cent.
static std::expected<std::uint64_t, Reason> read_amount(std::string_view field) {
    auto cents = read_hundredths(field);
    if (!cents || *cents == 0) {
        return std::unexpected(Reason{Reason::BadAmount});
    }
    return *cents;
}

// A percentage is at most 100.00.
static std::expected<std::uint64_t, Reason> read_percentage(std::string_view field) {
    auto rate = read_hundredths(field);
    if (!rate || *rate > 10000) {
        return std::unexpected(Reason{Reason::BadPercentage});
    }
    return *rate;
}

// Read the fields after open or close.
static std::expected<std::string_view, Reason> read_account(const Fields &fields) {
    if (fields.size() != 2) {
        return std::unexpected(Reason{Reason::WrongFieldCount});
    }
    return read_name(fields[1]);
}

// Read the fields after deposit or withdraw.
static std::expected<Posting, Reason> read_posting(const Fields &fields) {
    if (fields.size() != 3) {
        return std::unexpected(Reason{Reason::WrongFieldCount});
    }
    auto name = read_name(fields[1]);
    if (!name) {
        return std::unexpected(name.error());
    }
    auto cents = read_amount(fields[2]);
    if (!cents) {
        return std::unexpected(cents.error());
    }
    return Posting{*name, *cents};
}

// Read the fields after transfer.
static std::expected<Movement, Reason> read_movement(const Fields &fields) {
    if (fields.size() != 4) {
        return std::unexpected(Reason{Reason::WrongFieldCount});
    }
    auto from = read_name(fields[1]);
    if (!from) {
        return std::unexpected(from.error());
    }
    auto to = read_name(fields[2]);
    if (!to) {
        return std::unexpected(to.error());
    }
    auto cents = read_amount(fields[3]);
    if (!cents) {
        return std::unexpected(cents.error());
    }
    return Movement{*from, *to, *cents};
}

// Read the field after interest.
static std::expected<std::uint64_t, Reason> read_rate(const Fields &fields) {
    if (fields.size() != 2) {
        return std::unexpected(Reason{Reason::WrongFieldCount});
    }
    return read_percentage(fields[1]);
}

std::expected<Operation, Reason> read_operation(std::string_view line) {
    Fields fields = split(line);
    std::string_view kind = fields[0];
    if (kind == "open") {
        return read_account(fields).transform([](auto name) { return Open{name}; });
    }
    if (kind == "deposit") {
        return read_posting(fields).transform([](auto posting) { return Deposit{posting}; });
    }
    if (kind == "withdraw") {
        return read_posting(fields).transform([](auto posting) { return Withdraw{posting}; });
    }
    if (kind == "transfer") {
        return read_movement(fields).transform([](auto movement) { return Transfer{movement}; });
    }
    if (kind == "interest") {
        return read_rate(fields).transform([](auto rate) { return Interest{rate}; });
    }
    if (kind == "close") {
        return read_account(fields).transform([](auto name) { return Close{name}; });
    }
    return std::unexpected(Reason{Reason::UnknownOperation});
}
