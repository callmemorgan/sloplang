#include "book.hpp"

#include "money.hpp"

#include <cstddef>
#include <cstdint>
#include <optional>
#include <string_view>
#include <variant>
#include <vector>

// Closed accounts count too.
static constexpr std::size_t max_accounts = 100;

// Work out the balance after money comes in.
static std::expected<std::uint64_t, Reason> credited(const Account &account, std::uint64_t cents) {
    std::uint64_t balance = account.balance + cents;
    if (balance > max_balance) {
        return std::unexpected(Reason{Reason::OverLimit, account.name});
    }
    return balance;
}

// Work out the balance after money goes out.
static std::expected<std::uint64_t, Reason> debited(const Account &account, std::uint64_t cents) {
    if (cents > account.balance) {
        return std::unexpected(Reason{Reason::NotEnoughMoney, account.name});
    }
    return account.balance - cents;
}

// Find an account by its name, whether it is open or closed.
static std::optional<std::size_t> find(const Book &book, std::string_view name) {
    for (std::size_t i = 0; i < book.accounts.size(); ++i) {
        if (book.accounts[i].name == name) {
            return i;
        }
    }
    return std::nullopt;
}

// Find an account that has to be open.
static std::expected<std::size_t, Reason> find_open(const Book &book, std::string_view name) {
    auto i = find(book, name);
    if (!i) {
        return std::unexpected(Reason{Reason::UnknownAccount, name});
    }
    if (book.accounts[*i].closed) {
        return std::unexpected(Reason{Reason::ClosedAccount, name});
    }
    return *i;
}

// Store the new balance and count the operation.
static void settle(Book &book, std::size_t i, std::uint64_t balance) {
    Account &account = book.accounts[i];
    account.balance = balance;
    ++account.operations;
}

static std::expected<void, Reason> open(Book &book, std::string_view name) {
    if (find(book, name)) {
        return std::unexpected(Reason{Reason::NameUsed, name});
    }
    if (book.accounts.size() == max_accounts) {
        return std::unexpected(Reason{Reason::TooManyAccounts});
    }
    book.accounts.push_back({.name = name, .balance = 0, .operations = 1, .closed = false});
    return {};
}

static std::expected<void, Reason> deposit(Book &book, const Posting &posting) {
    auto i = find_open(book, posting.name);
    if (!i) {
        return std::unexpected(i.error());
    }
    auto balance = credited(book.accounts[*i], posting.cents);
    if (!balance) {
        return std::unexpected(balance.error());
    }
    settle(book, *i, *balance);
    return {};
}

static std::expected<void, Reason> withdraw(Book &book, const Posting &posting) {
    auto i = find_open(book, posting.name);
    if (!i) {
        return std::unexpected(i.error());
    }
    auto balance = debited(book.accounts[*i], posting.cents);
    if (!balance) {
        return std::unexpected(balance.error());
    }
    settle(book, *i, *balance);
    return {};
}

// Check both accounts before either of them changes.
static std::expected<void, Reason> transfer(Book &book, const Movement &movement) {
    auto from = find_open(book, movement.from);
    if (!from) {
        return std::unexpected(from.error());
    }
    auto to = find_open(book, movement.to);
    if (!to) {
        return std::unexpected(to.error());
    }
    if (*from == *to) {
        return std::unexpected(Reason{Reason::SameAccount});
    }
    auto less = debited(book.accounts[*from], movement.cents);
    if (!less) {
        return std::unexpected(less.error());
    }
    auto more = credited(book.accounts[*to], movement.cents);
    if (!more) {
        return std::unexpected(more.error());
    }
    settle(book, *from, *less);
    settle(book, *to, *more);
    return {};
}

// Add interest to every open account. Work out all balances before any of them changes.
static std::expected<void, Reason> add_interest(Book &book, std::uint64_t rate) {
    std::vector<std::uint64_t> balances;
    for (const Account &account : book.accounts) {
        auto balance = credited(account, interest(account.balance, rate));
        if (!balance) {
            return std::unexpected(balance.error());
        }
        balances.push_back(*balance);
    }
    for (std::size_t i = 0; i < balances.size(); ++i) {
        if (!book.accounts[i].closed) {
            settle(book, i, balances[i]);
        }
    }
    return {};
}

static std::expected<void, Reason> close(Book &book, std::string_view name) {
    auto i = find_open(book, name);
    if (!i) {
        return std::unexpected(i.error());
    }
    Account &account = book.accounts[*i];
    if (account.balance != 0) {
        return std::unexpected(Reason{Reason::NotEmpty, name});
    }
    ++account.operations;
    account.closed = true;
    return {};
}

template <class... Cases> struct Overloaded : Cases... {
    using Cases::operator()...;
};

std::expected<void, Reason> apply(Book &book, const Operation &operation) {
    Overloaded carry_out{
        [&](const Open &request) { return open(book, request.name); },
        [&](const Deposit &request) { return deposit(book, request.posting); },
        [&](const Withdraw &request) { return withdraw(book, request.posting); },
        [&](const Transfer &request) { return transfer(book, request.movement); },
        [&](const Interest &request) { return add_interest(book, request.rate); },
        [&](const Close &request) { return close(book, request.name); },
    };
    return std::visit(carry_out, operation);
}
