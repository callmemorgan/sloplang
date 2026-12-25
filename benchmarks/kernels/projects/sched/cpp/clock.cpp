#include "clock.hpp"

#include <format>

// Read a text that is all digits. The caller limits its length.
static std::optional<int> digits(std::string_view text) {
    int n = 0;
    for (char c : text) {
        if (c < '0' || c > '9') {
            return std::nullopt;
        }
        n = n * 10 + (c - '0');
    }
    return n;
}

// Read a number with one or two digits and no leading zero.
static std::optional<int> number(std::string_view text) {
    if (text.empty() || text.size() > 2 || (text.size() == 2 && text[0] == '0')) {
        return std::nullopt;
    }
    return digits(text);
}

// Read the two digits of a minute, 00 to 59.
static std::optional<int> minute(std::string_view text) {
    if (text.size() != 2) {
        return std::nullopt;
    }
    auto n = digits(text);
    return n && *n < 60 ? n : std::nullopt;
}

std::optional<int> read_time(std::string_view text) {
    auto colon = text.find(':');
    if (colon == text.npos) {
        return std::nullopt;
    }
    auto hours = number(text.substr(0, colon));
    auto rest = minute(text.substr(colon + 1));
    if (!hours || *hours >= 24 || !rest) {
        return std::nullopt;
    }
    return *hours * 60 + *rest;
}

std::optional<int> read_duration(std::string_view text) {
    auto h = text.find('h');
    if (h == text.npos) {
        if (!text.ends_with('m')) {
            return std::nullopt;
        }
        auto n = number(text.substr(0, text.size() - 1));
        return n && *n > 0 && *n < 60 ? n : std::nullopt;
    }
    auto hours = number(text.substr(0, h));
    if (!hours || *hours == 0) {
        return std::nullopt;
    }
    text.remove_prefix(h + 1);
    if (text.empty()) {
        return *hours * 60;
    }
    if (!text.ends_with('m')) {
        return std::nullopt;
    }
    auto rest = minute(text.substr(0, text.size() - 1));
    if (!rest) {
        return std::nullopt;
    }
    return *hours * 60 + *rest;
}

std::string show_time(int minutes) {
    auto time = std::format("{}:{:02}", minutes / 60 % 24, minutes % 60);
    if (minutes < 1440) {
        return time;
    }
    return std::format("day {} {}", minutes / 1440 + 1, time);
}

std::string show_duration(int minutes) {
    int hours = minutes / 60, rest = minutes % 60;
    if (hours == 0) {
        return std::format("{}m", rest);
    }
    if (rest == 0) {
        return std::format("{}h", hours);
    }
    return std::format("{}h{:02}m", hours, rest);
}
