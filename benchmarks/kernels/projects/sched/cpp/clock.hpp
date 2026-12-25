#pragma once

#include <optional>
#include <string>
#include <string_view>

// Read a time on day 1, such as 9:05.
std::optional<int> read_time(std::string_view text);

// Read a duration, such as 45m, 2h or 1h05m.
std::optional<int> read_duration(std::string_view text);

// Show a time, such as 9:05 or day 2 0:30.
std::string show_time(int minutes);

// Show a duration in its shortest form, such as 45m, 2h or 1h05m.
std::string show_duration(int minutes);
