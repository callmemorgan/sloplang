#include "parser.hpp"

#include "lexer.hpp"

#include <algorithm>

// How many parentheses can be open at once.
static constexpr std::size_t max_depth = 50;

using Done = std::expected<void, TextError>;

// A line and the token in it that comes next.
struct Reader {
    Line line;
    Lexeme next;

    Done advance() {
        auto lexeme = next_token(line, next.end);
        if (!lexeme) {
            return std::unexpected(lexeme.error());
        }
        next = *lexeme;
        return {};
    }

    // Describe a mistake in the next token.
    TextError wrong(const Mistake &mistake) const { return mistake_at(line, next.start, mistake); }

    // Read a number, a cell or a sum in parentheses.
    Done value(Sheet &sheet, std::size_t depth) {
        switch (next.token.kind) {
        case Token::Number:
            sheet.steps.push_back({.kind = Step::Push, .number = next.token.number});
            break;
        case Token::Name:
            sheet.steps.push_back({.kind = Step::Load, .cell = next.token.cell});
            break;
        case Token::Open:
            if (depth == max_depth) {
                return std::unexpected(wrong({Mistake::TooDeep}));
            }
            if (auto done = advance(); !done) {
                return done;
            }
            if (auto done = sum(sheet, depth + 1); !done) {
                return done;
            }
            if (next.token.kind != Token::Close) {
                return std::unexpected(wrong({Mistake::ExpectedClose, next.token}));
            }
            break;
        default:
            return std::unexpected(wrong({Mistake::ExpectedValue, next.token}));
        }
        return advance();
    }

    // Read a value with an optional sign. A minus sign subtracts the value from zero.
    Done factor(Sheet &sheet, std::size_t depth) {
        auto sign = next.token.kind;
        if (sign == Token::Minus) {
            sheet.steps.push_back({.kind = Step::Push, .number = 0});
        }
        if (sign == Token::Plus || sign == Token::Minus) {
            if (auto done = advance(); !done) {
                return done;
            }
        }
        if (auto done = value(sheet, depth); !done) {
            return done;
        }
        if (sign == Token::Minus) {
            sheet.steps.push_back({.kind = Step::Apply, .op = Operator::Subtract});
        }
        return {};
    }

    // Read factors joined by * and /.
    Done product(Sheet &sheet, std::size_t depth) {
        if (auto done = factor(sheet, depth); !done) {
            return done;
        }
        while (next.token.kind == Token::Star || next.token.kind == Token::Slash) {
            auto op = next.token.kind == Token::Star ? Operator::Multiply : Operator::Divide;
            if (auto done = advance(); !done) {
                return done;
            }
            if (auto done = factor(sheet, depth); !done) {
                return done;
            }
            sheet.steps.push_back({.kind = Step::Apply, .op = op});
        }
        return {};
    }

    // Read products joined by + and -.
    Done sum(Sheet &sheet, std::size_t depth) {
        if (auto done = product(sheet, depth); !done) {
            return done;
        }
        while (next.token.kind == Token::Plus || next.token.kind == Token::Minus) {
            auto op = next.token.kind == Token::Plus ? Operator::Add : Operator::Subtract;
            if (auto done = advance(); !done) {
                return done;
            }
            if (auto done = product(sheet, depth); !done) {
                return done;
            }
            sheet.steps.push_back({.kind = Step::Apply, .op = op});
        }
        return {};
    }

    // Read what follows the name of a cell and set the cell.
    Done define(Sheet &sheet, Cell cell) {
        if (sheet.find(cell)) {
            return std::unexpected(wrong({Mistake::AlreadySet}));
        }
        if (auto done = advance(); !done) {
            return done;
        }
        if (next.token.kind != Token::Equals) {
            return std::unexpected(wrong({Mistake::ExpectedEquals, next.token}));
        }
        if (auto done = advance(); !done) {
            return done;
        }
        std::size_t start = sheet.steps.size();
        if (auto done = sum(sheet, 0); !done) {
            return done;
        }
        if (next.token.kind != Token::End) {
            return std::unexpected(wrong({Mistake::ExpectedOperator, next.token}));
        }
        sheet.set(cell, {start, sheet.steps.size()});
        return {};
    }
};

// Read one line. A blank line changes nothing.
static Done parse_line(const Line &line, Sheet &sheet) {
    auto next = next_token(line, 0);
    if (!next) {
        return std::unexpected(next.error());
    }
    Reader reader{line, *next};
    switch (next->token.kind) {
    case Token::Name:
        return reader.define(sheet, next->token.cell);
    case Token::End:
        return {};
    default:
        return std::unexpected(reader.wrong({Mistake::ExpectedCell, next->token}));
    }
}

std::expected<Sheet, TextError> parse(std::string_view src) {
    Sheet sheet;
    std::size_t number = 1;
    std::size_t start = 0;
    while (start < src.size()) {
        std::size_t end = std::min(src.find('\n', start), src.size());
        if (auto done = parse_line({src.substr(start, end - start), number}, sheet); !done) {
            return std::unexpected(done.error());
        }
        ++number;
        start = end + 1;
    }
    return sheet;
}
