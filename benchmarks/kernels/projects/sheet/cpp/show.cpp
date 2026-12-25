#include "show.hpp"

#include <iostream>

static std::ostream &operator<<(std::ostream &out, Cell cell) {
    return out << cell.column << cell.row;
}

static std::ostream &operator<<(std::ostream &out, const Token &token) {
    switch (token.kind) {
    case Token::Number:
        return out << token.number;
    case Token::Name:
        return out << token.cell;
    case Token::Plus:
        return out << "+";
    case Token::Minus:
        return out << "-";
    case Token::Star:
        return out << "*";
    case Token::Slash:
        return out << "/";
    case Token::Open:
        return out << "(";
    case Token::Close:
        return out << ")";
    case Token::Equals:
        return out << "=";
    case Token::End:
        return out << "the end";
    }
    return out;
}

static std::ostream &operator<<(std::ostream &out, const Mistake &mistake) {
    switch (mistake.kind) {
    case Mistake::UnknownCharacter:
        return out << "unknown character";
    case Mistake::NoSuchCell:
        return out << "no such cell";
    case Mistake::NumberTooBig:
        return out << "number too big";
    case Mistake::AlreadySet:
        return out << "cell already set";
    case Mistake::TooDeep:
        return out << "nesting too deep";
    case Mistake::ExpectedCell:
        return out << "expected a cell but found " << mistake.token;
    case Mistake::ExpectedEquals:
        return out << "expected = but found " << mistake.token;
    case Mistake::ExpectedValue:
        return out << "expected a value but found " << mistake.token;
    case Mistake::ExpectedOperator:
        return out << "expected an operator but found " << mistake.token;
    case Mistake::ExpectedClose:
        return out << "expected ) but found " << mistake.token;
    }
    return out;
}

std::ostream &operator<<(std::ostream &out, const TextError &error) {
    return out << "line " << error.line << ": " << error.mistake << " at column " << error.column;
}

static std::ostream &operator<<(std::ostream &out, Failure failure) {
    switch (failure) {
    case Failure::DependsOnItself:
        return out << "depends on itself";
    case Failure::DivisionByZero:
        return out << "division by zero";
    case Failure::ResultTooBig:
        return out << "number too big";
    }
    return out;
}

std::ostream &operator<<(std::ostream &out, const CellError &error) {
    return out << error.cell << ": " << error.failure;
}

void show_entries(std::span<const Entry> entries) {
    for (const Entry &entry : entries) {
        std::cout << entry.cell << " = " << entry.value << '\n';
    }
}
