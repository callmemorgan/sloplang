// The sheet has the columns A to H and the rows 1 to 99.
pub const COLUMNS: usize = 8;
pub const ROWS: usize = 99;

// The column is a capital letter. Rows count from 1.
#[derive(Clone, Copy, PartialEq)]
pub struct Cell {
    pub column: u8,
    pub row: usize,
}

#[derive(Clone, Copy, PartialEq)]
pub enum Token {
    Number(i64),
    Name(Cell),
    Plus,
    Minus,
    Star,
    Slash,
    Open,
    Close,
    Equals,
    End,
}

#[derive(Clone, Copy)]
pub enum Operator {
    Add,
    Subtract,
    Multiply,
    Divide,
}

// One step of a formula in postfix order. An operator replaces the two operands before it.
#[derive(Clone, Copy)]
pub enum Step {
    Push(i64),
    Load(Cell),
    Apply(Operator),
}

// The place of one formula in the list of steps that all formulas share.
#[derive(Clone, Copy)]
pub struct Formula {
    pub start: usize,
    pub end: usize,
}

// What is wrong with the text. If a token doesn't fit, the mistake holds that token.
pub enum Mistake {
    UnknownCharacter,
    NoSuchCell,
    NumberTooBig,
    AlreadySet,
    TooDeep,
    ExpectedCell(Token),
    ExpectedEquals(Token),
    ExpectedValue(Token),
    ExpectedOperator(Token),
    ExpectedClose(Token),
}

// Lines and columns count from 1.
pub struct TextError {
    pub line: usize,
    pub column: usize,
    pub mistake: Mistake,
}

// Why a formula has no value.
pub enum Failure {
    DependsOnItself,
    DivisionByZero,
    ResultTooBig,
}

pub struct CellError {
    pub cell: Cell,
    pub failure: Failure,
}

// The value of a cell that is set.
pub struct Entry {
    pub cell: Cell,
    pub value: i64,
}
