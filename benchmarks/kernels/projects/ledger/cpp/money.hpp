#pragma once

#include <cstdint>
#include <optional>
#include <string>
#include <string_view>

// The highest balance in cents. Multiplied by any rate, it still fits in 64 bits.
inline constexpr std::uint64_t max_balance = 100'000'000'000'000;

// Read a number like 12.05 as hundredths. With up to 13 digits before the point, it always fits.
std::optional<std::uint64_t> read_hundredths(std::string_view field);

// Work out the interest to the nearest cent. A half goes to the even cent.
std::uint64_t interest(std::uint64_t balance, std::uint64_t rate);

// Write cents as an amount like 12.05.
std::string show(std::uint64_t cents);
