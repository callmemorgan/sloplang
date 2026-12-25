#pragma once

#include <cstddef>
#include <cstdint>
#include <string_view>
#include <variant>
#include <vector>

// An account and an amount in cents.
struct Posting {
    std::string_view name;
    std::uint64_t cents;
};

// An amount in cents that goes from one account to another.
struct Movement {
    std::string_view from, to;
    std::uint64_t cents;
};

struct Open {
    std::string_view name;
};
struct Deposit {
    Posting posting;
};
struct Withdraw {
    Posting posting;
};
struct Transfer {
    Movement movement;
};
struct Interest {
    std::uint64_t rate;
};
struct Close {
    std::string_view name;
};

// What one line asks for. The rate of interest is in hundredths of a percent.
using Operation = std::variant<Open, Deposit, Withdraw, Transfer, Interest, Close>;

// Why a line fails, with the name of the account if there is one to blame.
struct Reason {
    enum Kind {
        UnknownOperation,
        WrongFieldCount,
        BadName,
        BadAmount,
        BadPercentage,
        NameUsed,
        TooManyAccounts,
        UnknownAccount,
        ClosedAccount,
        SameAccount,
        NotEnoughMoney,
        OverLimit,
        NotEmpty,
    } kind;
    std::string_view name = {};
};

// The first line that fails. Lines count from one.
struct Failure {
    std::size_t line;
    Reason reason;
};

// A closed account keeps its place in the book, with a balance of zero.
struct Account {
    std::string_view name;
    std::uint64_t balance;
    std::size_t operations;
    bool closed;
};

// All accounts in the order of opening.
struct Book {
    std::vector<Account> accounts;
};
