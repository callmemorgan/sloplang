#include "report.hpp"

#include "money.hpp"

#include <cstdint>
#include <print>
#include <string>

// Add up all balances. The balance of a closed account is zero.
static std::uint64_t total(const Book &book) {
    std::uint64_t sum = 0;
    for (const Account &account : book.accounts) {
        sum += account.balance;
    }
    return sum;
}

void print_report(const Book &book) {
    for (const Account &account : book.accounts) {
        std::string balance = account.closed ? "closed" : show(account.balance);
        std::println("{} {} {}", account.name, balance, account.operations);
    }
    std::println("total {}", show(total(book)));
}
