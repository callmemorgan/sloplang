#pragma once

#include <cstddef>
#include <cstdint>

// The sheet has the columns A to H and the rows 1 to 99.
inline constexpr std::size_t columns = 8;
inline constexpr std::size_t rows = 99;

// The column is a capital letter. Rows count from 1.
struct Cell {
    char column;
    std::size_t row;
};

struct Token {
    enum Kind { Number, Name, Plus, Minus, Star, Slash, Open, Close, Equals, End } kind;
    std::int64_t number = 0;
    Cell cell = {};
};

enum class Operator { Add, Subtract, Multiply, Divide };

// One step of a formula in postfix order. An operator replaces the two operands before it.
struct Step {
    enum Kind { Push, Load, Apply } kind;
    std::int64_t number = 0;
    Cell cell = {};
    Operator op = {};
};

// The place of one formula in the list of steps that all formulas share.
struct Formula {
    std::size_t start, end;
};

// What is wrong with the text. If a token doesn't fit, the mistake holds that token.
struct Mistake {
    enum Kind {
        UnknownCharacter,
        NoSuchCell,
        NumberTooBig,
        AlreadySet,
        TooDeep,
        ExpectedCell,
        ExpectedEquals,
        ExpectedValue,
        ExpectedOperator,
        ExpectedClose
    } kind;
    Token token = {};
};

// Lines and columns count from 1.
struct TextError {
    std::size_t line, column;
    Mistake mistake;
};

// Why a formula has no value.
enum class Failure { DependsOnItself, DivisionByZero, ResultTooBig };

struct CellError {
    Cell cell;
    Failure failure;
};

// The value of a cell that is set.
struct Entry {
    Cell cell;
    std::int64_t value;
};
