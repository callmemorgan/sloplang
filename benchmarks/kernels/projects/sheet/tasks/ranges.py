"""Add sum, min, max and count over a range of cells."""

import re

from ..cases import LARGEST, NAMES, SMALLEST, Stop, WRONG, formula, random_case as old_case

TASK = """
Add the functions `sum`, `min`, `max` and `count`, as in `A1 = -sum(B2:D5) * 2`. They can stand wherever a number can. The parentheses hold one range: two cells joined by `:`, any two opposite corners.

`count` is the number of cells in the range that are set, anywhere in the text. It works none of them out, so the range can contain the formula's own cell.

The others use the values of the set cells in the range. The formula gets to these by column and then by row, as if it named each one there. Only when all are known does `sum` add them, in the same order. It fails with `number too big` as soon as a result on the way doesn't fit. Without set cells, `sum` gives 0, but `min` and `max` fail with the new reason `empty range`.

A run of small letters is one token, so `sum2` is two. Any run but the four names is the mistake `no such function`, wherever it stands. The names and `:` can follow `but found` like all tokens, as in `expected an operator but found sum`. If part of a function is missing, `(`, `a cell`, `:` or `)` is expected, as in `expected : but found 7`. A function's parenthesis counts toward the nesting limit.
"""

SOLUTION = {
    "slop": r"""
=== model.slop
<<<<<<<
pub type Token =
  Number(i64) | Name(Cell) | Plus | Minus | Star | Slash | Open | Close | Equals | End
=======
// A function works on a range of cells.
pub type Function = Sum | Min | Max | Count

pub type Token =
  Number(i64)
  | Name(Cell)
  | Word(Function)
  | Plus
  | Minus
  | Star
  | Slash
  | Open
  | Close
  | Colon
  | Equals
  | End
>>>>>>>
<<<<<<<
// One step of a formula in postfix order. An operator replaces the two operands before it.
pub type Step = Push(i64) | Load(Cell) | Apply(Operator)
=======
// A function and two opposite corners of its range.
pub type Call = {function:Function,from:Cell,to:Cell}

// One step of a formula in postfix order. An operator replaces the two operands before it.
pub type Step = Push(i64) | Load(Cell) | Fold(Call) | Apply(Operator)
>>>>>>>
<<<<<<<
  | NoSuchCell
=======
  | NoSuchCell
  | NoSuchFunction
>>>>>>>
<<<<<<<
  | ExpectedOperator(Token)
=======
  | ExpectedOperator(Token)
  | ExpectedOpen(Token)
  | ExpectedColon(Token)
>>>>>>>
<<<<<<<
pub type Failure = DependsOnItself | DivisionByZero | ResultTooBig
=======
pub type Failure = DependsOnItself | DivisionByZero | ResultTooBig | EmptyRange
>>>>>>>
=== lexer.slop
<<<<<<<
use model.{Cell,Mistake,TextError,Token,columns,rows}
=======
use model.{Cell,Function,Mistake,TextError,Token,columns,rows}
>>>>>>>
<<<<<<<
fn is_digit(c:u8)->Bool = c>=48 && c<=57
=======
fn is_digit(c:u8)->Bool = c>=48 && c<=57

fn is_small(c:u8)->Bool = c>=97 && c<=122
>>>>>>>
<<<<<<<
fn symbol(c:u8)->Option[Token] =
=======
fn find_function(name:Bytes)->Option[Function] =
  if name=="sum" then Some(Sum)
  else if name=="min" then Some(Min)
  else if name=="max" then Some(Max)
  else if name=="count" then Some(Count)
  else None

// Read small letters up to the next other character. They have to name a function.
fn read_word(line:Line,start:usize)->Result[Lexeme,TextError] = {
  let text=line.text
  let mut end=start
  while end<text.len && is_small(text[end]) decreases text.len-end { end=end+1 }
  match find_function(text[start..end]) {
    Some(function) => Ok(Lexeme(Word(function),start,end)),
    None => Err(mistake_at(line,start,NoSuchFunction))
  }
}

fn symbol(c:u8)->Option[Token] =
>>>>>>>
<<<<<<<
  else if c==41 then Some(Close)
=======
  else if c==41 then Some(Close)
  else if c==58 then Some(Colon)
>>>>>>>
<<<<<<<
  if c>=65 && c<=90 { return read_cell(line,start) }
=======
  if c>=65 && c<=90 { return read_cell(line,start) }
  if is_small(c) { return read_word(line,start) }
>>>>>>>
=== parser.slop
<<<<<<<
use model.{Cell,Formula,Mistake,Operator,Step,TextError,Token}
=======
use model.{Call,Cell,Formula,Function,Mistake,Operator,Step,TextError,Token}
>>>>>>>
<<<<<<<
// Read a number, a cell or a sum in parentheses.
=======
// Read one corner of a range.
fn corner(mut r:Reader)->Result[Cell,TextError] = {
  let mistake=wrong(r,ExpectedCell(r.next.token))
  match r.next.token {
    Name(cell) => {
      advance(mut r)?
      Ok(cell)
    },
    Number(n) => Err(mistake),
    Word(function) => Err(mistake),
    Plus | Minus | Star | Slash | Open | Close | Colon | Equals | End => Err(mistake)
  }
}

// Read what follows the name of a function, up to the closing parenthesis.
fn call(mut r:Reader,mut sheet:Sheet,function:Function,depth:usize)->Result[Unit,TextError] = {
  advance(mut r)?
  if r.next.token!=Open { return Err(wrong(r,ExpectedOpen(r.next.token))) }
  if depth==max_depth() { return Err(wrong(r,TooDeep)) }
  advance(mut r)?
  let from=corner(mut r)?
  if r.next.token!=Colon { return Err(wrong(r,ExpectedColon(r.next.token))) }
  advance(mut r)?
  let to=corner(mut r)?
  if r.next.token!=Close { return Err(wrong(r,ExpectedClose(r.next.token))) }
  sheet.steps.push(Fold(Call(function,from,to)))
  Ok()
}

// Read a number, a cell, a function with its range or a sum in parentheses.
>>>>>>>
<<<<<<<
    Name(cell) => sheet.steps.push(Load(cell)),
=======
    Name(cell) => sheet.steps.push(Load(cell)),
    Word(function) => call(mut r,mut sheet,function,depth)?,
>>>>>>>
<<<<<<<
    Plus | Minus | Star | Slash | Close | Equals | End => {
=======
    Plus | Minus | Star | Slash | Close | Colon | Equals | End => {
>>>>>>>
<<<<<<<
    Plus | Minus | Star | Slash | Open | Close | Equals => Err(wrong(r,ExpectedCell(r.next.token)))
=======
    Word(function) => Err(wrong(r,ExpectedCell(r.next.token))),
    Plus | Minus | Star | Slash | Open | Close | Colon | Equals => {
      Err(wrong(r,ExpectedCell(r.next.token)))
    }
>>>>>>>
=== eval.slop
<<<<<<<
use model.{Cell,CellError,Entry,Failure,Operator,Step}
=======
use model.{Call,Cell,CellError,Entry,Failure,Function,Operator,Step}
>>>>>>>
<<<<<<<
// The progress of all cells by position, and the operands of the formulas at work.
=======
fn is_between(n a b:usize)->Bool = a<=n && n<=b || b<=n && n<=a

// List the cells in the range of a function that are set, by column and then by row.
fn set_cells(in sheet:Sheet,call:Call)->Vec[Cell] = {
  let mut cells=Vec[Cell]()
  for i in 0..sheet.formulas.len {
    let cell=cell_at(i)
    let column_fits=is_between(widen(cell.column),widen(call.from.column),widen(call.to.column))
    let row_fits=is_between(cell.row,call.from.row,call.to.row)
    if column_fits && row_fits && is_some(sheet.formulas[i]) { cells.push(cell) }
  }
  move(cells)
}

fn total(in values:Vec[i64])->Result[i64,Failure] = {
  let mut n:i64=0
  for i in 0..values.len { n=calculate(Add,n,values[i])? }
  Ok(n)
}

// Choose one of two values.
type Choice = fn(i64,i64)->i64 !{}

// Compare all values from first to last and return the one that is left.
fn best(in values:Vec[i64],choose:Choice)->Result[i64,Failure] = {
  if values.len==0 { return Err(EmptyRange) }
  let mut n=values[0]
  for i in 1..values.len { n=choose(n,values[i]) }
  Ok(n)
}

// The progress of all cells by position, and the operands of the formulas at work.
>>>>>>>
<<<<<<<
// Run a formula until it ends or needs a cell that isn't known yet. Return that cell's frame.
=======
// Work out a function, or return the frame of the first cell it needs that isn't known yet.
fn fold(mut m:Machine,in sheet:Sheet,call:Call)->Result[Option[Frame],Failure] = {
  let cells=set_cells(sheet,call)
  let mut values=Vec[i64]()
  if call.function!=Count {
    for i in 0..cells.len {
      let needed=load(mut m,sheet,cells[i])?
      if is_some(needed) { return Ok(needed) }
      values.push(m.operands.pop())
    }
  }
  let result=match call.function {
    Sum => total(values)?,
    Min => best(values,|a b| if a<b then a else b)?,
    Max => best(values,|a b| if a>b then a else b)?,
    Count => i64(cells.len)
  }
  m.operands.push(result)
  Ok(None)
}

// Run a formula until it ends or needs a cell that isn't known yet. Return that cell's frame.
>>>>>>>
<<<<<<<
        let needed=load(mut m,sheet,cell)?
=======
        let needed=load(mut m,sheet,cell)?
        if is_some(needed) { return Ok(needed) }
      },
      Fold(call) => {
        let needed=fold(mut m,sheet,call)?
>>>>>>>
=== show.slop
<<<<<<<
use model.{Cell,CellError,Entry,Failure,Mistake,TextError,Token}
=======
use model.{Cell,CellError,Entry,Failure,Function,Mistake,TextError,Token}
>>>>>>>
<<<<<<<
fn show_token(token:Token)->Unit = match token {
=======
fn show_function(function:Function)->Unit = match function {
  Sum => print_bytes("sum"),
  Min => print_bytes("min"),
  Max => print_bytes("max"),
  Count => print_bytes("count")
}

fn show_token(token:Token)->Unit = match token {
>>>>>>>
<<<<<<<
  Name(cell) => show_cell(cell),
=======
  Name(cell) => show_cell(cell),
  Word(function) => show_function(function),
>>>>>>>
<<<<<<<
  Close => print_bytes(")"),
=======
  Close => print_bytes(")"),
  Colon => print_bytes(":"),
>>>>>>>
<<<<<<<
  NoSuchCell => print_bytes("no such cell"),
=======
  NoSuchCell => print_bytes("no such cell"),
  NoSuchFunction => print_bytes("no such function"),
>>>>>>>
<<<<<<<
  ExpectedOperator(token) => show_expected("an operator",token),
=======
  ExpectedOperator(token) => show_expected("an operator",token),
  ExpectedOpen(token) => show_expected("(",token),
  ExpectedColon(token) => show_expected(":",token),
>>>>>>>
<<<<<<<
  ResultTooBig => print_bytes("number too big")
=======
  ResultTooBig => print_bytes("number too big"),
  EmptyRange => print_bytes("empty range")
>>>>>>>
""",
    "rs": r"""
=== model.rs
<<<<<<<
#[derive(Clone, Copy, PartialEq)]
pub enum Token {
=======
// A function works on a range of cells.
#[derive(Clone, Copy, PartialEq)]
pub enum Function {
    Sum,
    Min,
    Max,
    Count,
}

#[derive(Clone, Copy, PartialEq)]
pub enum Token {
>>>>>>>
<<<<<<<
    Name(Cell),
=======
    Name(Cell),
    Word(Function),
>>>>>>>
<<<<<<<
    Close,
=======
    Close,
    Colon,
>>>>>>>
<<<<<<<
// One step of a formula in postfix order. An operator replaces the two operands before it.
=======
// A function and two opposite corners of its range.
#[derive(Clone, Copy)]
pub struct Call {
    pub function: Function,
    pub from: Cell,
    pub to: Cell,
}

// One step of a formula in postfix order. An operator replaces the two operands before it.
>>>>>>>
<<<<<<<
    Load(Cell),
=======
    Load(Cell),
    Fold(Call),
>>>>>>>
<<<<<<<
    NoSuchCell,
=======
    NoSuchCell,
    NoSuchFunction,
>>>>>>>
<<<<<<<
    ExpectedOperator(Token),
=======
    ExpectedOperator(Token),
    ExpectedOpen(Token),
    ExpectedColon(Token),
>>>>>>>
<<<<<<<
    ResultTooBig,
=======
    ResultTooBig,
    EmptyRange,
>>>>>>>
=== lexer.rs
<<<<<<<
use crate::model::{COLUMNS, Cell, Mistake, ROWS, TextError, Token};
=======
use crate::model::{COLUMNS, Cell, Function, Mistake, ROWS, TextError, Token};
>>>>>>>
<<<<<<<
fn symbol(c: u8) -> Option<Token> {
=======
fn find_function(name: &[u8]) -> Option<Function> {
    match name {
        b"sum" => Some(Function::Sum),
        b"min" => Some(Function::Min),
        b"max" => Some(Function::Max),
        b"count" => Some(Function::Count),
        _ => None,
    }
}

// Read small letters up to the next other character. They have to name a function.
fn read_word(line: Line, start: usize) -> Result<Lexeme, TextError> {
    let mut end = start;
    while end < line.text.len() && line.text[end].is_ascii_lowercase() {
        end += 1;
    }
    match find_function(&line.text[start..end]) {
        Some(function) => Ok(Lexeme {
            token: Token::Word(function),
            start,
            end,
        }),
        None => Err(mistake_at(line, start, Mistake::NoSuchFunction)),
    }
}

fn symbol(c: u8) -> Option<Token> {
>>>>>>>
<<<<<<<
        b')' => Some(Token::Close),
=======
        b')' => Some(Token::Close),
        b':' => Some(Token::Colon),
>>>>>>>
<<<<<<<
        b'A'..=b'Z' => read_cell(line, start),
=======
        b'A'..=b'Z' => read_cell(line, start),
        b'a'..=b'z' => read_word(line, start),
>>>>>>>
=== parser.rs
<<<<<<<
use crate::model::{Cell, Formula, Mistake, Operator, Step, TextError, Token};
=======
use crate::model::{Call, Cell, Formula, Function, Mistake, Operator, Step, TextError, Token};
>>>>>>>
<<<<<<<
    // Read a number, a cell or a sum in parentheses.
=======
    // Read one corner of a range.
    fn corner(&mut self) -> Result<Cell, TextError> {
        let Token::Name(cell) = self.next.token else {
            return Err(self.wrong(Mistake::ExpectedCell(self.next.token)));
        };
        self.advance()?;
        Ok(cell)
    }

    // Read what follows the name of a function, up to the closing parenthesis.
    fn call(
        &mut self,
        sheet: &mut Sheet,
        function: Function,
        depth: usize,
    ) -> Result<(), TextError> {
        self.advance()?;
        if self.next.token != Token::Open {
            return Err(self.wrong(Mistake::ExpectedOpen(self.next.token)));
        }
        if depth == MAX_DEPTH {
            return Err(self.wrong(Mistake::TooDeep));
        }
        self.advance()?;
        let from = self.corner()?;
        if self.next.token != Token::Colon {
            return Err(self.wrong(Mistake::ExpectedColon(self.next.token)));
        }
        self.advance()?;
        let to = self.corner()?;
        if self.next.token != Token::Close {
            return Err(self.wrong(Mistake::ExpectedClose(self.next.token)));
        }
        sheet.steps.push(Step::Fold(Call { function, from, to }));
        Ok(())
    }

    // Read a number, a cell, a function with its range or a sum in parentheses.
>>>>>>>
<<<<<<<
            Token::Name(cell) => sheet.steps.push(Step::Load(cell)),
=======
            Token::Name(cell) => sheet.steps.push(Step::Load(cell)),
            Token::Word(function) => self.call(sheet, function, depth)?,
>>>>>>>
=== eval.rs
<<<<<<<
use crate::model::{Cell, CellError, Entry, Failure, Operator, Step};
=======
use crate::model::{Call, Cell, CellError, Entry, Failure, Function, Operator, Step};
>>>>>>>
<<<<<<<
    n.ok_or(Failure::ResultTooBig)
=======
    n.ok_or(Failure::ResultTooBig)
}

fn is_between<T: Ord>(n: T, a: T, b: T) -> bool {
    a <= n && n <= b || b <= n && n <= a
}

// List the cells in the range of a function that are set, by column and then by row.
fn set_cells(sheet: &Sheet, call: Call) -> Vec<Cell> {
    let mut cells = Vec::new();
    for (i, formula) in sheet.formulas.iter().enumerate() {
        let cell = cell_at(i);
        let column_fits = is_between(cell.column, call.from.column, call.to.column);
        let row_fits = is_between(cell.row, call.from.row, call.to.row);
        if column_fits && row_fits && formula.is_some() {
            cells.push(cell);
        }
    }
    cells
}

fn total(values: &[i64]) -> Result<i64, Failure> {
    values
        .iter()
        .try_fold(0, |n, &value| calculate(Operator::Add, n, value))
>>>>>>>
<<<<<<<
    // Run a formula until it ends or needs a cell that isn't known yet. Return that cell's frame.
=======
    // Work out a function, or return the frame of the first cell it needs that isn't known yet.
    fn fold(&mut self, sheet: &Sheet, call: Call) -> Result<Option<Frame>, Failure> {
        let cells = set_cells(sheet, call);
        let mut values = Vec::new();
        if call.function != Function::Count {
            for &cell in &cells {
                let needed = self.load(sheet, cell)?;
                if needed.is_some() {
                    return Ok(needed);
                }
                values.push(self.pop());
            }
        }
        let result = match call.function {
            Function::Sum => total(&values)?,
            Function::Min => values.into_iter().min().ok_or(Failure::EmptyRange)?,
            Function::Max => values.into_iter().max().ok_or(Failure::EmptyRange)?,
            Function::Count => cells.len() as i64,
        };
        self.operands.push(result);
        Ok(None)
    }

    // Run a formula until it ends or needs a cell that isn't known yet. Return that cell's frame.
>>>>>>>
<<<<<<<
                    let needed = self.load(sheet, cell)?;
=======
                    let needed = self.load(sheet, cell)?;
                    if needed.is_some() {
                        return Ok(needed);
                    }
                }
                Step::Fold(call) => {
                    let needed = self.fold(sheet, call)?;
>>>>>>>
=== show.rs
<<<<<<<
use crate::model::{Cell, CellError, Entry, Failure, Mistake, TextError, Token};
=======
use crate::model::{Cell, CellError, Entry, Failure, Function, Mistake, TextError, Token};
>>>>>>>
<<<<<<<
impl Display for Token {
=======
impl Display for Function {
    fn fmt(&self, f: &mut Formatter) -> Result {
        match self {
            Function::Sum => write!(f, "sum"),
            Function::Min => write!(f, "min"),
            Function::Max => write!(f, "max"),
            Function::Count => write!(f, "count"),
        }
    }
}

impl Display for Token {
>>>>>>>
<<<<<<<
            Token::Name(cell) => write!(f, "{cell}"),
=======
            Token::Name(cell) => write!(f, "{cell}"),
            Token::Word(function) => write!(f, "{function}"),
>>>>>>>
<<<<<<<
            Token::Close => write!(f, ")"),
=======
            Token::Close => write!(f, ")"),
            Token::Colon => write!(f, ":"),
>>>>>>>
<<<<<<<
            Mistake::NoSuchCell => write!(f, "no such cell"),
=======
            Mistake::NoSuchCell => write!(f, "no such cell"),
            Mistake::NoSuchFunction => write!(f, "no such function"),
>>>>>>>
<<<<<<<
            Mistake::ExpectedOperator(token) => write!(f, "expected an operator but found {token}"),
=======
            Mistake::ExpectedOperator(token) => write!(f, "expected an operator but found {token}"),
            Mistake::ExpectedOpen(token) => write!(f, "expected ( but found {token}"),
            Mistake::ExpectedColon(token) => write!(f, "expected : but found {token}"),
>>>>>>>
<<<<<<<
            Failure::ResultTooBig => write!(f, "number too big"),
=======
            Failure::ResultTooBig => write!(f, "number too big"),
            Failure::EmptyRange => write!(f, "empty range"),
>>>>>>>
""",
    "cpp": r"""
=== model.hpp
<<<<<<<
struct Token {
    enum Kind { Number, Name, Plus, Minus, Star, Slash, Open, Close, Equals, End } kind;
    std::int64_t number = 0;
    Cell cell = {};
=======
// A function works on a range of cells.
enum class Function { Sum, Min, Max, Count };

struct Token {
    enum Kind {
        Number,
        Name,
        Word,
        Plus,
        Minus,
        Star,
        Slash,
        Open,
        Close,
        Colon,
        Equals,
        End
    } kind;
    std::int64_t number = 0;
    Cell cell = {};
    Function function = {};
>>>>>>>
<<<<<<<
// One step of a formula in postfix order. An operator replaces the two operands before it.
=======
// A function and two opposite corners of its range.
struct Call {
    Function function;
    Cell from, to;
};

// One step of a formula in postfix order. An operator replaces the two operands before it.
>>>>>>>
<<<<<<<
    enum Kind { Push, Load, Apply } kind;
    std::int64_t number = 0;
    Cell cell = {};
=======
    enum Kind { Push, Load, Fold, Apply } kind;
    std::int64_t number = 0;
    Cell cell = {};
    Call call = {};
>>>>>>>
<<<<<<<
        NoSuchCell,
=======
        NoSuchCell,
        NoSuchFunction,
>>>>>>>
<<<<<<<
        ExpectedOperator,
=======
        ExpectedOperator,
        ExpectedOpen,
        ExpectedColon,
>>>>>>>
<<<<<<<
enum class Failure { DependsOnItself, DivisionByZero, ResultTooBig };
=======
enum class Failure { DependsOnItself, DivisionByZero, ResultTooBig, EmptyRange };
>>>>>>>
=== lexer.cpp
<<<<<<<
static bool is_digit(char c) { return c >= '0' && c <= '9'; }
=======
static bool is_digit(char c) { return c >= '0' && c <= '9'; }

static bool is_small(char c) { return c >= 'a' && c <= 'z'; }
>>>>>>>
<<<<<<<
static std::optional<Token> symbol(char c) {
=======
static std::optional<Function> find_function(std::string_view name) {
    if (name == "sum") {
        return Function::Sum;
    }
    if (name == "min") {
        return Function::Min;
    }
    if (name == "max") {
        return Function::Max;
    }
    if (name == "count") {
        return Function::Count;
    }
    return std::nullopt;
}

// Read small letters up to the next other character. They have to name a function.
static std::expected<Lexeme, TextError> read_word(const Line &line, std::size_t start) {
    std::size_t end = start;
    while (end < line.text.size() && is_small(line.text[end])) {
        ++end;
    }
    auto function = find_function(line.text.substr(start, end - start));
    if (!function) {
        return std::unexpected(mistake_at(line, start, {Mistake::NoSuchFunction}));
    }
    return Lexeme{{.kind = Token::Word, .function = *function}, start, end};
}

static std::optional<Token> symbol(char c) {
>>>>>>>
<<<<<<<
        return Token{Token::Close};
=======
        return Token{Token::Close};
    case ':':
        return Token{Token::Colon};
>>>>>>>
<<<<<<<
    auto token = symbol(c);
=======
    if (is_small(c)) {
        return read_word(line, start);
    }
    auto token = symbol(c);
>>>>>>>
=== parser.cpp
<<<<<<<
    // Read a number, a cell or a sum in parentheses.
=======
    // Read one corner of a range.
    std::expected<Cell, TextError> corner() {
        if (next.token.kind != Token::Name) {
            return std::unexpected(wrong({Mistake::ExpectedCell, next.token}));
        }
        Cell cell = next.token.cell;
        if (auto done = advance(); !done) {
            return std::unexpected(done.error());
        }
        return cell;
    }

    // Read what follows the name of a function, up to the closing parenthesis.
    Done call(Sheet &sheet, Function function, std::size_t depth) {
        if (auto done = advance(); !done) {
            return done;
        }
        if (next.token.kind != Token::Open) {
            return std::unexpected(wrong({Mistake::ExpectedOpen, next.token}));
        }
        if (depth == max_depth) {
            return std::unexpected(wrong({Mistake::TooDeep}));
        }
        if (auto done = advance(); !done) {
            return done;
        }
        auto from = corner();
        if (!from) {
            return std::unexpected(from.error());
        }
        if (next.token.kind != Token::Colon) {
            return std::unexpected(wrong({Mistake::ExpectedColon, next.token}));
        }
        if (auto done = advance(); !done) {
            return done;
        }
        auto to = corner();
        if (!to) {
            return std::unexpected(to.error());
        }
        if (next.token.kind != Token::Close) {
            return std::unexpected(wrong({Mistake::ExpectedClose, next.token}));
        }
        sheet.steps.push_back({.kind = Step::Fold, .call = {function, *from, *to}});
        return {};
    }

    // Read a number, a cell, a function with its range or a sum in parentheses.
>>>>>>>
<<<<<<<
            sheet.steps.push_back({.kind = Step::Load, .cell = next.token.cell});
=======
            sheet.steps.push_back({.kind = Step::Load, .cell = next.token.cell});
            break;
        case Token::Word:
            if (auto done = call(sheet, next.token.function, depth); !done) {
                return done;
            }
>>>>>>>
=== eval.cpp
<<<<<<<
#include <optional>
=======
#include <algorithm>
#include <optional>
>>>>>>>
<<<<<<<
// The progress of all cells by position, and the operands of the formulas at work.
=======
static bool is_between(std::size_t n, std::size_t a, std::size_t b) {
    return (a <= n && n <= b) || (b <= n && n <= a);
}

// List the cells in the range of a function that are set, by column and then by row.
static std::vector<Cell> set_cells(const Sheet &sheet, const Call &call) {
    std::vector<Cell> cells;
    for (std::size_t i = 0; i < sheet.formulas.size(); ++i) {
        Cell cell = cell_at(i);
        bool column_fits = is_between(cell.column, call.from.column, call.to.column);
        bool row_fits = is_between(cell.row, call.from.row, call.to.row);
        if (column_fits && row_fits && sheet.formulas[i]) {
            cells.push_back(cell);
        }
    }
    return cells;
}

static std::expected<std::int64_t, Failure> total(const std::vector<std::int64_t> &values) {
    std::int64_t n = 0;
    for (std::int64_t value : values) {
        auto next = calculate(Operator::Add, n, value);
        if (!next) {
            return next;
        }
        n = *next;
    }
    return n;
}

// The progress of all cells by position, and the operands of the formulas at work.
>>>>>>>
<<<<<<<
    // Run a formula until it ends or needs a cell that isn't known yet. Return that cell's frame.
=======
    // Work out a function, or return the frame of the first cell it needs that isn't known yet.
    std::expected<std::optional<Frame>, Failure> fold(const Sheet &sheet, const Call &call) {
        std::vector<Cell> cells = set_cells(sheet, call);
        std::vector<std::int64_t> values;
        if (call.function != Function::Count) {
            for (Cell cell : cells) {
                auto needed = load(sheet, cell);
                if (!needed || *needed) {
                    return needed;
                }
                values.push_back(pop());
            }
        }
        if (cells.empty() && (call.function == Function::Min || call.function == Function::Max)) {
            return std::unexpected(Failure::EmptyRange);
        }
        std::expected<std::int64_t, Failure> result;
        switch (call.function) {
        case Function::Sum:
            result = total(values);
            break;
        case Function::Min:
            result = std::ranges::min(values);
            break;
        case Function::Max:
            result = std::ranges::max(values);
            break;
        case Function::Count:
            result = cells.size();
            break;
        }
        if (!result) {
            return std::unexpected(result.error());
        }
        operands.push_back(*result);
        return std::nullopt;
    }

    // Run a formula until it ends or needs a cell that isn't known yet. Return that cell's frame.
>>>>>>>
<<<<<<<
                auto needed = load(sheet, step.cell);
=======
                auto needed = load(sheet, step.cell);
                if (!needed || *needed) {
                    return needed;
                }
                break;
            }
            case Step::Fold: {
                auto needed = fold(sheet, step.call);
>>>>>>>
=== show.cpp
<<<<<<<
static std::ostream &operator<<(std::ostream &out, const Token &token) {
=======
static std::ostream &operator<<(std::ostream &out, Function function) {
    switch (function) {
    case Function::Sum:
        return out << "sum";
    case Function::Min:
        return out << "min";
    case Function::Max:
        return out << "max";
    case Function::Count:
        return out << "count";
    }
    return out;
}

static std::ostream &operator<<(std::ostream &out, const Token &token) {
>>>>>>>
<<<<<<<
        return out << token.cell;
=======
        return out << token.cell;
    case Token::Word:
        return out << token.function;
>>>>>>>
<<<<<<<
        return out << ")";
=======
        return out << ")";
    case Token::Colon:
        return out << ":";
>>>>>>>
<<<<<<<
        return out << "no such cell";
=======
        return out << "no such cell";
    case Mistake::NoSuchFunction:
        return out << "no such function";
>>>>>>>
<<<<<<<
        return out << "expected an operator but found " << mistake.token;
=======
        return out << "expected an operator but found " << mistake.token;
    case Mistake::ExpectedOpen:
        return out << "expected ( but found " << mistake.token;
    case Mistake::ExpectedColon:
        return out << "expected : but found " << mistake.token;
>>>>>>>
<<<<<<<
    case Failure::ResultTooBig:
        return out << "number too big";
=======
    case Failure::ResultTooBig:
        return out << "number too big";
    case Failure::EmptyRange:
        return out << "empty range";
>>>>>>>
""",
    "go": r"""
=== model.go
<<<<<<<
type TokenKind int
=======
// A function works on a range of cells.
type Function int

const (
	Sum Function = iota
	Min
	Max
	Count
)

type TokenKind int
>>>>>>>
<<<<<<<
	Name
=======
	Name
	Word
>>>>>>>
<<<<<<<
	Close
=======
	Close
	Colon
>>>>>>>
<<<<<<<
	kind   TokenKind
	number int64
	cell   Cell
=======
	kind     TokenKind
	number   int64
	cell     Cell
	function Function
>>>>>>>
<<<<<<<
type StepKind int
=======
// A function and two opposite corners of its range.
type Call struct {
	function Function
	from, to Cell
}

type StepKind int
>>>>>>>
<<<<<<<
	Load
=======
	Load
	Fold
>>>>>>>
<<<<<<<
	kind   StepKind
	number int64
	cell   Cell
=======
	kind   StepKind
	number int64
	cell   Cell
	call   Call
>>>>>>>
<<<<<<<
	NoSuchCell
=======
	NoSuchCell
	NoSuchFunction
>>>>>>>
<<<<<<<
	ExpectedOperator
=======
	ExpectedOperator
	ExpectedOpen
	ExpectedColon
>>>>>>>
<<<<<<<
	ResultTooBig
=======
	ResultTooBig
	EmptyRange
>>>>>>>
=== lexer.go
<<<<<<<
	return c >= '0' && c <= '9'
=======
	return c >= '0' && c <= '9'
}

func isSmall(c byte) bool {
	return c >= 'a' && c <= 'z'
>>>>>>>
<<<<<<<
func symbol(c byte) (TokenKind, bool) {
=======
func findFunction(name []byte) (Function, bool) {
	switch string(name) {
	case "sum":
		return Sum, true
	case "min":
		return Min, true
	case "max":
		return Max, true
	case "count":
		return Count, true
	}
	return 0, false
}

// Read small letters up to the next other character. They have to name a function.
func readWord(line Line, start int) (Lexeme, error) {
	end := start
	for end < len(line.text) && isSmall(line.text[end]) {
		end++
	}
	function, ok := findFunction(line.text[start:end])
	if !ok {
		return Lexeme{}, mistakeAt(line, start, Mistake{kind: NoSuchFunction})
	}
	return Lexeme{Token{kind: Word, function: function}, start, end}, nil
}

func symbol(c byte) (TokenKind, bool) {
>>>>>>>
<<<<<<<
		return Close, true
=======
		return Close, true
	case ':':
		return Colon, true
>>>>>>>
<<<<<<<
	kind, ok := symbol(c)
=======
	if isSmall(c) {
		return readWord(line, start)
	}
	kind, ok := symbol(c)
>>>>>>>
=== parser.go
<<<<<<<
// Read a number, a cell or a sum in parentheses.
=======
// Read one corner of a range.
func (r *Reader) corner() (Cell, error) {
	token := r.next.token
	if token.kind != Name {
		return Cell{}, r.wrong(Mistake{ExpectedCell, token})
	}
	return token.cell, r.advance()
}

// Read what follows the name of a function, up to the closing parenthesis.
func (r *Reader) call(sheet *Sheet, function Function, depth int) error {
	if err := r.advance(); err != nil {
		return err
	}
	if r.next.token.kind != Open {
		return r.wrong(Mistake{ExpectedOpen, r.next.token})
	}
	if depth == maxDepth {
		return r.wrong(Mistake{kind: TooDeep})
	}
	if err := r.advance(); err != nil {
		return err
	}
	from, err := r.corner()
	if err != nil {
		return err
	}
	if r.next.token.kind != Colon {
		return r.wrong(Mistake{ExpectedColon, r.next.token})
	}
	if err := r.advance(); err != nil {
		return err
	}
	to, err := r.corner()
	if err != nil {
		return err
	}
	if r.next.token.kind != Close {
		return r.wrong(Mistake{ExpectedClose, r.next.token})
	}
	sheet.steps = append(sheet.steps, Step{kind: Fold, call: Call{function, from, to}})
	return nil
}

// Read a number, a cell, a function with its range or a sum in parentheses.
>>>>>>>
<<<<<<<
		sheet.steps = append(sheet.steps, Step{kind: Load, cell: token.cell})
=======
		sheet.steps = append(sheet.steps, Step{kind: Load, cell: token.cell})
	case Word:
		if err := r.call(sheet, token.function, depth); err != nil {
			return err
		}
>>>>>>>
=== eval.go
<<<<<<<
import "math"
=======
import (
	"math"
	"slices"
)
>>>>>>>
<<<<<<<
// The progress of all cells by position, and the operands of the formulas at work.
=======
func isBetween(n, a, b int) bool {
	return a <= n && n <= b || b <= n && n <= a
}

// List the cells in the range of a function that are set, by column and then by row.
func setCells(sheet *Sheet, call Call) []Cell {
	var cells []Cell
	for i, formula := range sheet.formulas {
		cell := cellAt(i)
		columnFits := isBetween(int(cell.column), int(call.from.column), int(call.to.column))
		rowFits := isBetween(cell.row, call.from.row, call.to.row)
		if columnFits && rowFits && formula != nil {
			cells = append(cells, cell)
		}
	}
	return cells
}

func total(values []int64) (n int64, err error) {
	for _, value := range values {
		n, err = calculate(Add, n, value)
		if err != nil {
			return 0, err
		}
	}
	return n, nil
}

// The progress of all cells by position, and the operands of the formulas at work.
>>>>>>>
<<<<<<<
// Run a formula until it ends or needs a cell that isn't known yet. Return that cell's frame.
=======
// Work out a function, or return the frame of the first cell it needs that isn't known yet.
func (m *Machine) fold(sheet *Sheet, call Call) (*Frame, error) {
	cells := setCells(sheet, call)
	var values []int64
	if call.function != Count {
		for _, cell := range cells {
			needed, err := m.load(sheet, cell)
			if needed != nil || err != nil {
				return needed, err
			}
			values = append(values, m.pop())
		}
	}
	if len(cells) == 0 && (call.function == Min || call.function == Max) {
		return nil, EmptyRange
	}
	var result int64
	switch call.function {
	case Sum:
		var err error
		result, err = total(values)
		if err != nil {
			return nil, err
		}
	case Min:
		result = slices.Min(values)
	case Max:
		result = slices.Max(values)
	case Count:
		result = int64(len(cells))
	}
	m.operands = append(m.operands, result)
	return nil, nil
}

// Run a formula until it ends or needs a cell that isn't known yet. Return that cell's frame.
>>>>>>>
<<<<<<<
			needed, err := m.load(sheet, step.cell)
=======
			needed, err := m.load(sheet, step.cell)
			if needed != nil || err != nil {
				return needed, err
			}
		case Fold:
			needed, err := m.fold(sheet, step.call)
>>>>>>>
=== show.go
<<<<<<<
func (token Token) String() string {
=======
func (function Function) String() string {
	switch function {
	case Sum:
		return "sum"
	case Min:
		return "min"
	case Max:
		return "max"
	default:
		return "count"
	}
}

func (token Token) String() string {
>>>>>>>
<<<<<<<
		return token.cell.String()
=======
		return token.cell.String()
	case Word:
		return token.function.String()
>>>>>>>
<<<<<<<
		return ")"
=======
		return ")"
	case Colon:
		return ":"
>>>>>>>
<<<<<<<
		return "no such cell"
=======
		return "no such cell"
	case NoSuchFunction:
		return "no such function"
>>>>>>>
<<<<<<<
		return fmt.Sprint("expected an operator but found ", mistake.token)
=======
		return fmt.Sprint("expected an operator but found ", mistake.token)
	case ExpectedOpen:
		return fmt.Sprint("expected ( but found ", mistake.token)
	case ExpectedColon:
		return fmt.Sprint("expected : but found ", mistake.token)
>>>>>>>
<<<<<<<
		return "division by zero"
	default:
		return "number too big"
=======
		return "division by zero"
	case ResultTooBig:
		return "number too big"
	default:
		return "empty range"
>>>>>>>
""",
}

DEEP = b"A1 = " + b"(" * 49 + b"%b" + b")" * 49 + b"\nB1 = 4\nB3 = 3\n"

CASES = {
    "every function": b"A1 = 3\nA2 = -8\nB2 = 7\nC1 = sum(A1:B2)\nC2 = min(A1:B2) * 2\nC3 = max(A1:B2)\nC4 = count(A1:B3) - 1\n",
    "any two corners": b"A3 = 1\nB1 = 2\nB2 = 10\nB4 = 200\nC3 = 3000\nD2 = 40000\nD4 = 500000\nD5 = 3\nE2 = 4\n"
                       b"F1 = sum(B2:D4)\nF2 = sum(D4:B2)\nF3 = sum(D2:B4)\nF4 = sum(B4:D2)\n",
    "part of a formula": b"A1 = -sum(B1:B3) * (max(B1 : B3)- +min( B3:B1 ))/count (B2:B2)\nB1 = 4\nB2 = 9\nB3 = -2",
    "empty cells don't count": b"A1 = -5\nA3 = -2\nA6 = -9\nB1 = max(A1:A9)\nB3 = 4\nC1 = min(B2:B9)\nC2 = count(A2:B9)\nC3 = sum(A2:B9)\nC4 = count(D1:E9) - sum(D1:E9)\n",
    "values that are worked out on the way": b"A1 = 100 - sum(B1:B3)\nB1 = B3 * 2\nB2 = sum(C1:C9) + max(C1:C1)\nB3 = C1 + 1\nC1 = 5\n",
    "count with its own cell": b"A1 = count(A3:A1)\nA3 = 4\nA2 = count(H99:A1) * 10\nH99 = 5\n",
    "count works nothing out": b"A1 = count(B1:B3) + C1\nB2 = 1 / 0\nC1 = 3 / A9\n",
    "no cell in the range": b"A1 = 7 + sum(B1:C9)\nA2 = 1 - max(C9:B1)\nA3 = 1 / 0\n",
    "its own cell in the range": b"A1 = 1\nA2 = max(A1:A3)\nA3 = 1 / 0\n",
    "a cycle through two ranges": b"A5 = max(C1:C3)\nC2 = 1 + D1\nD1 = 2 - min(A1:B9)\n",
    "column by column": b"A1 = sum(C1:B2)\nB2 = 9223372036854775807 * 2\nC1 = 1 / 0\n",
    "a failure before its own cell": b"A1 = B3\nB3 = sum(B1:B4)\nB1 = 1 / 0\n",
    "all values before the sum": b"A1 = sum(B1:B3)\nB1 = 9223372036854775807\nB2 = 1\nB3 = 1 / 0\n",
    "too big on the way": b"A1 = 1\nA2 = sum(B1:B3)\nB1 = 9223372036854775807\nB2 = 1\nB3 = -7\n",
    "too big in every other order": b"A1 = sum(B1:C2)\nA2 = sum(C2:B1) - 1\nB1 = 1\nB2 = -5\nC1 = 9223372036854775807\nC2 = 3\n",
    "a function in forty-nine parentheses": DEEP % b"sum(B1:B3)" + b"A2 = " + b"(" * 50 + b"sum 7",
    "a function in fifty parentheses": DEEP % b"(1 + sum(B1:B3))",
    "another name": b"A1 = 1\nA2 = 2 * sums(A1:A1) $\n",
    "a name with a digit": b"A1 = min2(B1:B2)\n",
    "a name at the start of a line": b"A1 = 2\nsum = A1\n",
    "a name after a number": b"A1 = 2 max(B1:B2)\n",
    "a range without a function": b"A1 = B1:B2\n",
    "one cell instead of a range": b"A1 = 1\nA2 = sum(A1)\n",
    "a corner that isn't a cell": b"A1 = count(B1:-B2)\n",
    "three corners": b"A1 = sum(B1:B2:B3)\n",
}

TOKEN = re.compile(rb" *(?:([0-9]+)|([A-Z][0-9]*)|([a-z]+)|([-+*/()=:])|(\Z)|)")
RANKS = {"+": 1, "-": 1, "*": 2, "/": 2}


def tokens(line):
    """Yield the kind, the text and the column of each token. A character is its own kind."""
    at = 0
    while found := TOKEN.match(line, at):
        number, cell, word, character, end = (part and part.decode() for part in found.groups())
        text = number or cell or word or character or ""
        column, at = found.end() - len(text) + 1, found.end()
        if number:
            n = int(number.lstrip("0")[:20] or "0")
            if n > LARGEST:
                raise Stop("number too big", column)
            yield "number", n, column
        elif cell:
            if cell not in NAMES:
                raise Stop("no such cell", column)
            yield "cell", cell, column
        elif word:
            if word not in ("sum", "min", "max", "count"):
                raise Stop("no such function", column)
            yield "function", word, column
        elif end is None and not character:
            raise Stop("unknown character", column)
        else:
            yield character or "end", character or "the end", column


def parse(line, sheet):
    """Add one line to the sheet. A formula is a tree with numbers, cells, (function, cells) and (operator, left, right)."""
    rest = tokens(line)
    token = next(rest)

    def take(kind, name):
        nonlocal token
        found, text, column = token
        if found != kind:
            raise Stop(f"expected {name} but found {text}", column)
        token = next(rest) if kind != "end" else token
        return text

    def enter(depth):
        if token[0] == "(" and depth == 50:
            raise Stop("nesting too deep", token[2])
        take("(", "(")

    def value(depth):
        if token[0] == "(":
            enter(depth)
            inside = operation(1, depth + 1)
        elif token[0] == "function":
            word = take("function", "")
            enter(depth)
            corners = [take("cell", "a cell")]
            take(":", ":")
            corners.append(take("cell", "a cell"))
            columns, rows = sorted(cell[0] for cell in corners), sorted(int(cell[1:]) for cell in corners)
            inside = word, [cell for cell in NAMES if columns[0] <= cell[0] <= columns[1] and rows[0] <= int(cell[1:]) <= rows[1]]
        else:
            return take(token[0] if token[0] == "cell" else "number", "a value")
        take(")", ")")
        return inside

    def operation(rank, depth):
        """Read operators of this rank and above."""
        if rank == 3:
            sign = take(token[0], "") if token[0] in ("+", "-") else "+"
            return ("-", 0, value(depth)) if sign == "-" else value(depth)
        left = operation(rank + 1, depth)
        while RANKS.get(token[0]) == rank:
            left = take(token[0], ""), left, operation(rank + 1, depth)
        return left

    if token[0] == "end":
        return
    if token[1] in sheet:
        raise Stop("cell already set", token[2])
    cell = take("cell", "a cell")
    take("=", "=")
    tree = operation(1, 0)
    take("end", "an operator")
    sheet[cell] = tree


def work_out(sheet):
    """Return the value of every cell that is set."""
    values, running = {}, []

    def fail(reason):
        raise Stop(f"{running[-1]}: {reason}")

    def fit(n):
        return n if SMALLEST <= n <= LARGEST else fail("number too big")

    def look_up(cell):
        if cell in running:
            fail("depends on itself")
        if cell in sheet and cell not in values:
            running.append(cell)
            values[cell] = run(sheet[cell])
            running.pop()
        return values.get(cell, 0)

    def run(tree):
        match tree:
            case int():
                return tree
            case str():
                return look_up(tree)
            case "count", cells:
                return len(sheet.keys() & cells)
            case word, cells:
                found = [look_up(cell) for cell in cells if cell in sheet]
                if word == "sum":
                    return [fit(sum(found[:i])) for i in range(len(found) + 1)][-1]
                return {"min": min, "max": max}[word](found) if found else fail("empty range")
            case operator, left, right:
                a, b = run(left), run(right)
                if operator == "/":
                    if b == 0:
                        fail("division by zero")
                    return fit(abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1))
                return fit(a + b if operator == "+" else a - b if operator == "-" else a * b)

    return {cell: look_up(cell) for cell in NAMES if cell in sheet}


def model(data):
    sheet = {}
    for number, line in enumerate(data.split(b"\n"), 1):
        try:
            parse(line, sheet)
        except Stop as stop:
            reason, column = stop.args
            return f"line {number}: {reason} at column {column}\n", 1
    try:
        return "".join(f"{cell} = {value}\n" for cell, value in work_out(sheet).items()), 0
    except Stop as stop:
        return f"{stop}\n", 1


CELLS = [f"{letter}{row}" for letter in "ABCD" for row in range(1, 5)]
BAD_CALLS = ["sum", "sum(", "sum()", "max A1:A2", "min(A1", "count(A1)", "max(A1 B2)", "sum(A1:B2", "min(A1:B2:C3)", "sum(A1:B2, C3)", "sum(1:A2)", "max(-A1:B2)",
             "count((A1:B2))", "min(A1:2)", "max(A1:)", "sum(B1:B2 + 1)", "sum(A1:A100)", "Sum(A1:A2)", "summ(A1:A2)", "sumcount(A1:A2)", "min2(A1:A2)",
             "x", ":", "A1:B2", "(A1:B2)", "sum:", "2max(A1:B2)", "A1 sum(A1:B2)"]
# What the output has to contain. Some appear twice, or they would be rare.
RESULTS = ["= "] * 6 + ["no such function", "no such function", "expected (", "expected (", "expected a cell", "expected :", "expected :", "expected )", "expected an operator",
                        "expected an operator", "found :", "nesting too deep", "nesting too deep", "line", ": empty range", ": empty range", ": depends on itself", ": depends on itself",
                        ": division by zero", ": division by zero", ": number too big", ": number too big"]


def call(rng):
    return f"{rng.choice(['sum', 'sum', 'min', 'max', 'count'])}{rng.choice(['(', '(', ' ( '])}{rng.choice(CELLS)}{rng.choice([':', ':', ' : '])}{rng.choice(CELLS)})"


def sheet_text(rng):
    """Write a few cells. Formulas mostly use functions, and some numbers are so big that a sum may not fit."""
    names = rng.sample([*CELLS, "E1", "H99"], rng.randrange(2, 8))
    lines = []
    for name in names:
        kind = rng.random()
        if kind < 0.4:
            text = str(rng.choice([*range(-9, 10), LARGEST, LARGEST - 5, -LARGEST]))
        elif kind < 0.6:
            text = call(rng)
        else:
            text = formula(rng, [call(rng), call(rng), rng.choice(names), "E5"])
        lines.append(f"{name} = {text}")
    if rng.random() < 0.1:
        inside = f"{'(' * 49}{rng.choice(['', '', '1 + ('])}{call(rng)}"
        lines.append(f"F1 = {inside}{')' * (inside.count('(') - 1)}")
    return lines


def random_case(rng):
    """Write sheets until one has the wanted result."""
    if rng.random() < 0.1:
        return old_case(rng)
    wanted = rng.choice(RESULTS)
    while True:
        lines = sheet_text(rng)
        if wanted[0] not in ":=":
            i = rng.randrange(len(lines))
            at = rng.choice([0, lines[i].index("=") + 1, rng.randrange(len(lines[i]) + 1)])
            lines[i] = lines[i][:at] + rng.choice([*BAD_CALLS, *BAD_CALLS, *WRONG]) + lines[i][at + rng.randrange(3):]
        data = "\n".join(lines).encode() + rng.choice([b"", b"\n"])
        if wanted in model(data)[0]:
            return data
