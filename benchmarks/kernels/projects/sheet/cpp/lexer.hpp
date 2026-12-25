#pragma once

#include "model.hpp"

#include <expected>
#include <string_view>

// One line of the text without its newline.
struct Line {
    std::string_view text;
    std::size_t number;
};

// A token and its place in the line. The end is the byte after it.
struct Lexeme {
    Token token;
    std::size_t start, end;
};

// Describe a mistake in the token that starts here.
TextError mistake_at(const Line &line, std::size_t start, const Mistake &mistake);

// Skip spaces and read one token.
std::expected<Lexeme, TextError> next_token(const Line &line, std::size_t from);
