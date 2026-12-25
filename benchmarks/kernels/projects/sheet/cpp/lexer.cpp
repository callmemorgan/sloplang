#include "lexer.hpp"

#include <optional>

TextError mistake_at(const Line &line, std::size_t start, const Mistake &mistake) {
    return {line.number, start + 1, mistake};
}

static bool is_digit(char c) { return c >= '0' && c <= '9'; }

static std::expected<Lexeme, TextError> read_number(const Line &line, std::size_t start) {
    std::int64_t n = 0;
    std::size_t end = start;
    while (end < line.text.size() && is_digit(line.text[end])) {
        int digit = line.text[end] - '0';
        if (__builtin_mul_overflow(n, 10, &n) || __builtin_add_overflow(n, digit, &n)) {
            return std::unexpected(mistake_at(line, start, {Mistake::NumberTooBig}));
        }
        ++end;
    }
    return Lexeme{{.kind = Token::Number, .number = n}, start, end};
}

// Read a capital letter and all digits after it. A row can't start with a zero.
static std::expected<Lexeme, TextError> read_cell(const Line &line, std::size_t start) {
    char column = line.text[start];
    std::size_t row = 0;
    std::size_t end = start + 1;
    while (end < line.text.size() && is_digit(line.text[end])) {
        row = row * 10 + (line.text[end] - '0');
        if (row == 0 || row > rows) {
            return std::unexpected(mistake_at(line, start, {Mistake::NoSuchCell}));
        }
        ++end;
    }
    if (row == 0 || static_cast<std::size_t>(column - 'A') >= columns) {
        return std::unexpected(mistake_at(line, start, {Mistake::NoSuchCell}));
    }
    return Lexeme{{.kind = Token::Name, .cell = {column, row}}, start, end};
}

static std::optional<Token> symbol(char c) {
    switch (c) {
    case '+':
        return Token{Token::Plus};
    case '-':
        return Token{Token::Minus};
    case '*':
        return Token{Token::Star};
    case '/':
        return Token{Token::Slash};
    case '(':
        return Token{Token::Open};
    case ')':
        return Token{Token::Close};
    case '=':
        return Token{Token::Equals};
    default:
        return std::nullopt;
    }
}

std::expected<Lexeme, TextError> next_token(const Line &line, std::size_t from) {
    std::size_t start = from;
    while (start < line.text.size() && line.text[start] == ' ') {
        ++start;
    }
    if (start == line.text.size()) {
        return Lexeme{{Token::End}, start, start};
    }
    char c = line.text[start];
    if (is_digit(c)) {
        return read_number(line, start);
    }
    if (c >= 'A' && c <= 'Z') {
        return read_cell(line, start);
    }
    auto token = symbol(c);
    if (!token) {
        return std::unexpected(mistake_at(line, start, {Mistake::UnknownCharacter}));
    }
    return Lexeme{*token, start, start + 1};
}
