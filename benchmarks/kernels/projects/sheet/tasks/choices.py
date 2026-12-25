"""Compare two sums and choose between two values. Only the chosen one is worked out."""

import re

from ..cases import LARGEST, NAMES, SMALLEST, Stop, random_case as old_case

TASK = """
Formulas can now compare and choose.

`=`, `<>`, `<`, `<=`, `>` and `>=` compare two sums and give 1 or 0, as in `A1 = B1 + 1 <= C1`. A comparison can be a whole formula or stand in parentheses. The first `=` in a line still sets the cell. Comparisons can't be chained: in `1 < 2 < 3`, the second `<` is the mistake `chained comparison`, but `(1 < 2) < 3` is fine.

`if(CONDITION, A, B)` can stand wherever a number can, also after a sign. Its three values are formulas. The result is B if the condition is 0, otherwise A. The other value isn't worked out, so it can't fail, even if it refers to its own cell. Its text still has to be right.

`if`, `<>`, `<=` and `>=` are each one token, whatever comes next. Other small letters stay unknown characters.

The parenthesis after `if` counts toward the nesting limit. Another token there is `expected ( but found TOKEN`. A comma follows each of the first two values (`expected , but found TOKEN`) and a closing parenthesis the third (`expected ) but found TOKEN`). But as soon as `)` follows the first or second value, or a comma the third, stop with `if needs three values` at the column of that `if`.
"""

SOLUTION = {
    "slop": r'''
=== eval.slop
<<<<<<<
// A formula at work. The steps before next are done.
type Frame = {cell:Cell,next:usize,end:usize}

// Combine two operands. Division rounds toward zero.
=======
// A formula at work. The steps before next are done or skipped.
type Frame = {cell:Cell,next:usize,end:usize}

// Give 1 for true and 0 for false.
fn truth(holds:Bool)->i64 = if holds then 1 else 0

// Combine two operands. Division rounds toward zero. A comparison gives 1 or 0.
>>>>>>>
<<<<<<<
    if b== -1 then map_error(0 -? a,|e| ResultTooBig) else Ok(a/b)
  }
=======
    if b== -1 then map_error(0 -? a,|e| ResultTooBig) else Ok(a/b)
  },
  IsEqual => Ok(truth(a==b)),
  IsUnequal => Ok(truth(a!=b)),
  IsLess => Ok(truth(a<b)),
  IsAtMost => Ok(truth(a<=b)),
  IsGreater => Ok(truth(a>b)),
  IsAtLeast => Ok(truth(a>=b))
>>>>>>>
<<<<<<<
  while frame.next<frame.end decreases frame.end-frame.next {
=======
  while frame.next<frame.end decreases frame.end-frame.next {
    let mut next=frame.next+1
>>>>>>>
<<<<<<<
      }
    }
    frame=Frame(frame.cell,frame.next+1,frame.end)
=======
      },
      Skip(target) => { next=target },
      SkipIfZero(target) => { if m.operands.pop()==0 { next=target } }
    }
    frame=Frame(frame.cell,next,frame.end)
>>>>>>>
=== lexer.slop
<<<<<<<
  else if c==61 then Some(Equals)
=======
  else if c==44 then Some(Comma)
  else if c==61 then Some(Equals)
  else if c==60 then Some(Less)
  else if c==62 then Some(Greater)
  else None

// Find a token of two characters.
fn pair(text:Bytes,start:usize)->Option[Token] =
  if starts_with(text,start,"<>") then Some(Unequal)
  else if starts_with(text,start,"<=") then Some(AtMost)
  else if starts_with(text,start,">=") then Some(AtLeast)
  else if starts_with(text,start,"if") then Some(If)
>>>>>>>
<<<<<<<
  if start==text.len { return Ok(Lexeme(End,start,start)) }
=======
  if start==text.len { return Ok(Lexeme(End,start,start)) }
  match pair(text,start) {
    Some(token) => { return Ok(Lexeme(token,start,start+2)) },
    None => ()
  }
>>>>>>>
=== model.slop
<<<<<<<
  Number(i64) | Name(Cell) | Plus | Minus | Star | Slash | Open | Close | Equals | End

pub type Operator = Add | Subtract | Multiply | Divide

// One step of a formula in postfix order. An operator replaces the two operands before it.
pub type Step = Push(i64) | Load(Cell) | Apply(Operator)
=======
  Number(i64)
  | Name(Cell)
  | Plus
  | Minus
  | Star
  | Slash
  | Open
  | Close
  | Comma
  | Equals
  | Unequal
  | Less
  | AtMost
  | Greater
  | AtLeast
  | If
  | End

pub type Operator =
  Add
  | Subtract
  | Multiply
  | Divide
  | IsEqual
  | IsUnequal
  | IsLess
  | IsAtMost
  | IsGreater
  | IsAtLeast

// One step of a formula in postfix order. An operator replaces the two operands before it.
// A skip goes on at a later step. SkipIfZero takes the operand before it and skips if that is 0.
pub type Step = Push(i64) | Load(Cell) | Apply(Operator) | Skip(usize) | SkipIfZero(usize)
>>>>>>>
<<<<<<<
  | TooDeep
=======
  | TooDeep
  | ChainedComparison
  | NotThreeValues
>>>>>>>
<<<<<<<
  | ExpectedOperator(Token)
=======
  | ExpectedOperator(Token)
  | ExpectedOpen(Token)
  | ExpectedComma(Token)
>>>>>>>
=== parser.slop
<<<<<<<
use std.option.{is_some}
=======
use std.option.{Option,is_some}
>>>>>>>
<<<<<<<
// Read a number, a cell or a sum in parentheses.
=======
// Read the parenthesis that opens at this depth.
fn open(mut r:Reader,depth:usize)->Result[Unit,TextError] = {
  if r.next.token!=Open { return Err(wrong(r,ExpectedOpen(r.next.token))) }
  if depth==max_depth() { return Err(wrong(r,TooDeep)) }
  advance(mut r)
}

// Read the comma after one of the first two values of an if. The start is that of the if.
fn comma(mut r:Reader,start:usize)->Result[Unit,TextError] = {
  if r.next.token==Close { return Err(mistake_at(r.line,start,NotThreeValues)) }
  if r.next.token!=Comma { return Err(wrong(r,ExpectedComma(r.next.token))) }
  advance(mut r)
}

// Read an if up to its last parenthesis. The steps skip the value that isn't chosen.
fn choice(mut r:Reader,mut sheet:Sheet,depth:usize)->Result[Unit,TextError] = {
  let start=r.next.start
  advance(mut r)?
  open(mut r,depth)?
  comparison(mut r,mut sheet,depth+1)?
  comma(mut r,start)?
  let condition=sheet.steps.len
  sheet.steps.push(SkipIfZero(0))
  comparison(mut r,mut sheet,depth+1)?
  comma(mut r,start)?
  let first=sheet.steps.len
  sheet.steps.push(Skip(0))
  sheet.steps.set(condition,SkipIfZero(first+1))
  comparison(mut r,mut sheet,depth+1)?
  let second=sheet.steps.len
  sheet.steps.set(first,Skip(second))
  if r.next.token==Comma { return Err(mistake_at(r.line,start,NotThreeValues)) }
  if r.next.token!=Close { return Err(wrong(r,ExpectedClose(r.next.token))) }
  Ok()
}

// Read a number, a cell, an if or a comparison in parentheses.
>>>>>>>
<<<<<<<
      if depth==max_depth() { return Err(wrong(r,TooDeep)) }
      advance(mut r)?
      sum(mut r,mut sheet,depth+1)?
      if r.next.token!=Close { return Err(wrong(r,ExpectedClose(r.next.token))) }
    },
    Plus | Minus | Star | Slash | Close | Equals | End => {
      return Err(wrong(r,ExpectedValue(r.next.token)))
    }
=======
      open(mut r,depth)?
      comparison(mut r,mut sheet,depth+1)?
      if r.next.token!=Close { return Err(wrong(r,ExpectedClose(r.next.token))) }
    },
    If => choice(mut r,mut sheet,depth)?,
    Plus | Minus | Star | Slash | Close | Comma | Equals | Unequal | Less | AtMost | Greater
      | AtLeast | End => { return Err(wrong(r,ExpectedValue(r.next.token))) }
>>>>>>>
<<<<<<<

// Read what follows the name of a cell and set the cell.
=======

// Find the operator of a token that compares.
fn comparing(token:Token)->Option[Operator] =
  if token==Equals then Some(IsEqual)
  else if token==Unequal then Some(IsUnequal)
  else if token==Less then Some(IsLess)
  else if token==AtMost then Some(IsAtMost)
  else if token==Greater then Some(IsGreater)
  else if token==AtLeast then Some(IsAtLeast)
  else None

// Read a sum, or two sums that are compared.
fn comparison(mut r:Reader,mut sheet:Sheet,depth:usize)->Result[Unit,TextError] = {
  sum(mut r,mut sheet,depth)?
  match comparing(r.next.token) {
    Some(op) => {
      advance(mut r)?
      sum(mut r,mut sheet,depth)?
      sheet.steps.push(Apply(op))
      if is_some(comparing(r.next.token)) { return Err(wrong(r,ChainedComparison)) }
    },
    None => ()
  }
  Ok()
}

// Read what follows the name of a cell and set the cell.
>>>>>>>
<<<<<<<
  sum(mut r,mut sheet,0)?
=======
  comparison(mut r,mut sheet,0)?
>>>>>>>
<<<<<<<
    Plus | Minus | Star | Slash | Open | Close | Equals => Err(wrong(r,ExpectedCell(r.next.token)))
=======
    Plus | Minus | Star | Slash | Open | Close | Comma | Equals | Unequal | Less | AtMost | Greater
      | AtLeast | If => Err(wrong(r,ExpectedCell(r.next.token)))
>>>>>>>
=== show.slop
<<<<<<<
  Equals => print_bytes("="),
=======
  Comma => print_bytes(","),
  Equals => print_bytes("="),
  Unequal => print_bytes("<>"),
  Less => print_bytes("<"),
  AtMost => print_bytes("<="),
  Greater => print_bytes(">"),
  AtLeast => print_bytes(">="),
  If => print_bytes("if"),
>>>>>>>
<<<<<<<
  TooDeep => print_bytes("nesting too deep"),
=======
  TooDeep => print_bytes("nesting too deep"),
  ChainedComparison => print_bytes("chained comparison"),
  NotThreeValues => print_bytes("if needs three values"),
>>>>>>>
<<<<<<<
  ExpectedOperator(token) => show_expected("an operator",token),
=======
  ExpectedOperator(token) => show_expected("an operator",token),
  ExpectedOpen(token) => show_expected("(",token),
  ExpectedComma(token) => show_expected(",",token),
>>>>>>>
''',
    "rs": r'''
=== eval.rs
<<<<<<<
// A formula at work. The steps before next are done.
=======
// A formula at work. The steps before next are done or skipped.
>>>>>>>
<<<<<<<
// Combine two operands. Division rounds toward zero.
=======
// Combine two operands. Division rounds toward zero. A comparison gives 1 or 0.
>>>>>>>
<<<<<<<
        Operator::Divide => a.checked_div(b),
=======
        Operator::Divide => a.checked_div(b),
        Operator::IsEqual => Some(i64::from(a == b)),
        Operator::IsUnequal => Some(i64::from(a != b)),
        Operator::IsLess => Some(i64::from(a < b)),
        Operator::IsAtMost => Some(i64::from(a <= b)),
        Operator::IsGreater => Some(i64::from(a > b)),
        Operator::IsAtLeast => Some(i64::from(a >= b)),
>>>>>>>
<<<<<<<
        while frame.next < frame.end {
=======
        while frame.next < frame.end {
            let mut next = frame.next + 1;
>>>>>>>
<<<<<<<
            }
            frame.next += 1;
=======
                Step::Skip(target) => next = target,
                Step::SkipIfZero(target) => {
                    if self.pop() == 0 {
                        next = target;
                    }
                }
            }
            frame.next = next;
>>>>>>>
=== lexer.rs
<<<<<<<
        b'=' => Some(Token::Equals),
=======
        b',' => Some(Token::Comma),
        b'=' => Some(Token::Equals),
        b'<' => Some(Token::Less),
        b'>' => Some(Token::Greater),
        _ => None,
    }
}

// Find a token of two characters.
fn pair(text: &[u8]) -> Option<Token> {
    match text {
        [b'<', b'>', ..] => Some(Token::Unequal),
        [b'<', b'=', ..] => Some(Token::AtMost),
        [b'>', b'=', ..] => Some(Token::AtLeast),
        [b'i', b'f', ..] => Some(Token::If),
>>>>>>>
<<<<<<<
    };
=======
    };
    if let Some(token) = pair(&line.text[start..]) {
        return Ok(Lexeme {
            token,
            start,
            end: start + 2,
        });
    }
>>>>>>>
=== model.rs
<<<<<<<
    Equals,
=======
    Comma,
    Equals,
    Unequal,
    Less,
    AtMost,
    Greater,
    AtLeast,
    If,
>>>>>>>
<<<<<<<
    Divide,
}

// One step of a formula in postfix order. An operator replaces the two operands before it.
=======
    Divide,
    IsEqual,
    IsUnequal,
    IsLess,
    IsAtMost,
    IsGreater,
    IsAtLeast,
}

// One step of a formula in postfix order. An operator replaces the two operands before it.
// A skip goes on at a later step. SkipIfZero takes the operand before it and skips if that is 0.
>>>>>>>
<<<<<<<
    Apply(Operator),
=======
    Apply(Operator),
    Skip(usize),
    SkipIfZero(usize),
>>>>>>>
<<<<<<<
    TooDeep,
=======
    TooDeep,
    ChainedComparison,
    NotThreeValues,
>>>>>>>
<<<<<<<
    ExpectedOperator(Token),
=======
    ExpectedOperator(Token),
    ExpectedOpen(Token),
    ExpectedComma(Token),
>>>>>>>
=== parser.rs
<<<<<<<
const MAX_DEPTH: usize = 50;
=======
const MAX_DEPTH: usize = 50;

// Find the operator of a token that compares.
fn comparing(token: Token) -> Option<Operator> {
    match token {
        Token::Equals => Some(Operator::IsEqual),
        Token::Unequal => Some(Operator::IsUnequal),
        Token::Less => Some(Operator::IsLess),
        Token::AtMost => Some(Operator::IsAtMost),
        Token::Greater => Some(Operator::IsGreater),
        Token::AtLeast => Some(Operator::IsAtLeast),
        _ => None,
    }
}
>>>>>>>
<<<<<<<
    // Read a number, a cell or a sum in parentheses.
=======
    // Read the parenthesis that opens at this depth.
    fn open(&mut self, depth: usize) -> Result<(), TextError> {
        if self.next.token != Token::Open {
            return Err(self.wrong(Mistake::ExpectedOpen(self.next.token)));
        }
        if depth == MAX_DEPTH {
            return Err(self.wrong(Mistake::TooDeep));
        }
        self.advance()
    }

    // Read the comma after one of the first two values of an if. The start is that of the if.
    fn comma(&mut self, start: usize) -> Result<(), TextError> {
        match self.next.token {
            Token::Comma => self.advance(),
            Token::Close => Err(mistake_at(self.line, start, Mistake::NotThreeValues)),
            token => Err(self.wrong(Mistake::ExpectedComma(token))),
        }
    }

    // Read an if up to its last parenthesis. The steps skip the value that isn't chosen.
    fn choice(&mut self, sheet: &mut Sheet, depth: usize) -> Result<(), TextError> {
        let start = self.next.start;
        self.advance()?;
        self.open(depth)?;
        self.comparison(sheet, depth + 1)?;
        self.comma(start)?;
        let condition = sheet.steps.len();
        sheet.steps.push(Step::SkipIfZero(0));
        self.comparison(sheet, depth + 1)?;
        self.comma(start)?;
        let first = sheet.steps.len();
        sheet.steps.push(Step::Skip(0));
        sheet.steps[condition] = Step::SkipIfZero(first + 1);
        self.comparison(sheet, depth + 1)?;
        sheet.steps[first] = Step::Skip(sheet.steps.len());
        match self.next.token {
            Token::Close => Ok(()),
            Token::Comma => Err(mistake_at(self.line, start, Mistake::NotThreeValues)),
            token => Err(self.wrong(Mistake::ExpectedClose(token))),
        }
    }

    // Read a number, a cell, an if or a comparison in parentheses.
>>>>>>>
<<<<<<<
                if depth == MAX_DEPTH {
                    return Err(self.wrong(Mistake::TooDeep));
                }
                self.advance()?;
                self.sum(sheet, depth + 1)?;
=======
                self.open(depth)?;
                self.comparison(sheet, depth + 1)?;
>>>>>>>
<<<<<<<
            }
            token => return Err(self.wrong(Mistake::ExpectedValue(token))),
=======
            }
            Token::If => self.choice(sheet, depth)?,
            token => return Err(self.wrong(Mistake::ExpectedValue(token))),
>>>>>>>
<<<<<<<

    // Read what follows the name of a cell and set the cell.
=======

    // Read a sum, or two sums that are compared.
    fn comparison(&mut self, sheet: &mut Sheet, depth: usize) -> Result<(), TextError> {
        self.sum(sheet, depth)?;
        if let Some(op) = comparing(self.next.token) {
            self.advance()?;
            self.sum(sheet, depth)?;
            sheet.steps.push(Step::Apply(op));
            if comparing(self.next.token).is_some() {
                return Err(self.wrong(Mistake::ChainedComparison));
            }
        }
        Ok(())
    }

    // Read what follows the name of a cell and set the cell.
>>>>>>>
<<<<<<<
        self.sum(sheet, 0)?;
=======
        self.comparison(sheet, 0)?;
>>>>>>>
=== show.rs
<<<<<<<
            Token::Equals => write!(f, "="),
=======
            Token::Comma => write!(f, ","),
            Token::Equals => write!(f, "="),
            Token::Unequal => write!(f, "<>"),
            Token::Less => write!(f, "<"),
            Token::AtMost => write!(f, "<="),
            Token::Greater => write!(f, ">"),
            Token::AtLeast => write!(f, ">="),
            Token::If => write!(f, "if"),
>>>>>>>
<<<<<<<
            Mistake::TooDeep => write!(f, "nesting too deep"),
=======
            Mistake::TooDeep => write!(f, "nesting too deep"),
            Mistake::ChainedComparison => write!(f, "chained comparison"),
            Mistake::NotThreeValues => write!(f, "if needs three values"),
>>>>>>>
<<<<<<<
            Mistake::ExpectedOperator(token) => write!(f, "expected an operator but found {token}"),
=======
            Mistake::ExpectedOperator(token) => write!(f, "expected an operator but found {token}"),
            Mistake::ExpectedOpen(token) => write!(f, "expected ( but found {token}"),
            Mistake::ExpectedComma(token) => write!(f, "expected , but found {token}"),
>>>>>>>
''',
    "cpp": r'''
=== eval.cpp
<<<<<<<
// A formula at work. The steps before next are done.
=======
// A formula at work. The steps before next are done or skipped.
>>>>>>>
<<<<<<<
// Combine two operands. Division rounds toward zero.
=======
// Combine two operands. Division rounds toward zero. A comparison gives 1 or 0.
>>>>>>>
<<<<<<<
        break;
    }
=======
        break;
    case Operator::IsEqual:
        return a == b;
    case Operator::IsUnequal:
        return a != b;
    case Operator::IsLess:
        return a < b;
    case Operator::IsAtMost:
        return a <= b;
    case Operator::IsGreater:
        return a > b;
    case Operator::IsAtLeast:
        return a >= b;
    }
>>>>>>>
<<<<<<<
            const Step &step = sheet.steps[frame.next];
=======
            const Step &step = sheet.steps[frame.next];
            std::size_t next = frame.next + 1;
>>>>>>>
<<<<<<<
            }
            ++frame.next;
=======
            case Step::Skip:
                next = step.target;
                break;
            case Step::SkipIfZero:
                if (pop() == 0) {
                    next = step.target;
                }
                break;
            }
            frame.next = next;
>>>>>>>
=== lexer.cpp
<<<<<<<
    case '=':
        return Token{Token::Equals};
    default:
        return std::nullopt;
    }
}
=======
    case ',':
        return Token{Token::Comma};
    case '=':
        return Token{Token::Equals};
    case '<':
        return Token{Token::Less};
    case '>':
        return Token{Token::Greater};
    default:
        return std::nullopt;
    }
}

// Find a token of two characters.
static std::optional<Token> pair(std::string_view text) {
    if (text.starts_with("<>")) {
        return Token{Token::Unequal};
    }
    if (text.starts_with("<=")) {
        return Token{Token::AtMost};
    }
    if (text.starts_with(">=")) {
        return Token{Token::AtLeast};
    }
    if (text.starts_with("if")) {
        return Token{Token::If};
    }
    return std::nullopt;
}
>>>>>>>
<<<<<<<
        return Lexeme{{Token::End}, start, start};
=======
        return Lexeme{{Token::End}, start, start};
    }
    if (auto token = pair(line.text.substr(start))) {
        return Lexeme{*token, start, start + 2};
>>>>>>>
=== model.hpp
<<<<<<<
    enum Kind { Number, Name, Plus, Minus, Star, Slash, Open, Close, Equals, End } kind;
=======
    enum Kind {
        Number,
        Name,
        Plus,
        Minus,
        Star,
        Slash,
        Open,
        Close,
        Comma,
        Equals,
        Unequal,
        Less,
        AtMost,
        Greater,
        AtLeast,
        If,
        End
    } kind;
>>>>>>>
<<<<<<<
enum class Operator { Add, Subtract, Multiply, Divide };

// One step of a formula in postfix order. An operator replaces the two operands before it.
struct Step {
    enum Kind { Push, Load, Apply } kind;
    std::int64_t number = 0;
    Cell cell = {};
    Operator op = {};
=======
enum class Operator {
    Add,
    Subtract,
    Multiply,
    Divide,
    IsEqual,
    IsUnequal,
    IsLess,
    IsAtMost,
    IsGreater,
    IsAtLeast
};

// One step of a formula in postfix order. An operator replaces the two operands before it.
// A skip goes on at a later step. SkipIfZero takes the operand before it and skips if that is 0.
struct Step {
    enum Kind { Push, Load, Apply, Skip, SkipIfZero } kind;
    std::int64_t number = 0;
    Cell cell = {};
    Operator op = {};
    std::size_t target = 0;
>>>>>>>
<<<<<<<
        TooDeep,
=======
        TooDeep,
        ChainedComparison,
        NotThreeValues,
>>>>>>>
<<<<<<<
        ExpectedOperator,
=======
        ExpectedOperator,
        ExpectedOpen,
        ExpectedComma,
>>>>>>>
=== parser.cpp
<<<<<<<
#include <algorithm>
=======
#include <algorithm>
#include <optional>
>>>>>>>
<<<<<<<
using Done = std::expected<void, TextError>;
=======
using Done = std::expected<void, TextError>;

// Find the operator of a token that compares.
static std::optional<Operator> comparing(const Token &token) {
    switch (token.kind) {
    case Token::Equals:
        return Operator::IsEqual;
    case Token::Unequal:
        return Operator::IsUnequal;
    case Token::Less:
        return Operator::IsLess;
    case Token::AtMost:
        return Operator::IsAtMost;
    case Token::Greater:
        return Operator::IsGreater;
    case Token::AtLeast:
        return Operator::IsAtLeast;
    default:
        return std::nullopt;
    }
}
>>>>>>>
<<<<<<<
    // Read a number, a cell or a sum in parentheses.
=======
    // Read the parenthesis that opens at this depth.
    Done open(std::size_t depth) {
        if (next.token.kind != Token::Open) {
            return std::unexpected(wrong({Mistake::ExpectedOpen, next.token}));
        }
        if (depth == max_depth) {
            return std::unexpected(wrong({Mistake::TooDeep}));
        }
        return advance();
    }

    // Read the comma after one of the first two values of an if. The start is that of the if.
    Done comma(std::size_t start) {
        if (next.token.kind == Token::Close) {
            return std::unexpected(mistake_at(line, start, {Mistake::NotThreeValues}));
        }
        if (next.token.kind != Token::Comma) {
            return std::unexpected(wrong({Mistake::ExpectedComma, next.token}));
        }
        return advance();
    }

    // Read an if up to its last parenthesis. The steps skip the value that isn't chosen.
    Done choice(Sheet &sheet, std::size_t depth) {
        std::size_t start = next.start;
        if (auto done = advance(); !done) {
            return done;
        }
        if (auto done = open(depth); !done) {
            return done;
        }
        if (auto done = comparison(sheet, depth + 1); !done) {
            return done;
        }
        if (auto done = comma(start); !done) {
            return done;
        }
        std::size_t condition = sheet.steps.size();
        sheet.steps.push_back({.kind = Step::SkipIfZero});
        if (auto done = comparison(sheet, depth + 1); !done) {
            return done;
        }
        if (auto done = comma(start); !done) {
            return done;
        }
        std::size_t first = sheet.steps.size();
        sheet.steps.push_back({.kind = Step::Skip});
        sheet.steps[condition].target = first + 1;
        if (auto done = comparison(sheet, depth + 1); !done) {
            return done;
        }
        sheet.steps[first].target = sheet.steps.size();
        if (next.token.kind == Token::Comma) {
            return std::unexpected(mistake_at(line, start, {Mistake::NotThreeValues}));
        }
        if (next.token.kind != Token::Close) {
            return std::unexpected(wrong({Mistake::ExpectedClose, next.token}));
        }
        return {};
    }

    // Read a number, a cell, an if or a comparison in parentheses.
>>>>>>>
<<<<<<<
            if (depth == max_depth) {
                return std::unexpected(wrong({Mistake::TooDeep}));
            }
            if (auto done = advance(); !done) {
                return done;
            }
            if (auto done = sum(sheet, depth + 1); !done) {
=======
            if (auto done = open(depth); !done) {
                return done;
            }
            if (auto done = comparison(sheet, depth + 1); !done) {
>>>>>>>
<<<<<<<
                return std::unexpected(wrong({Mistake::ExpectedClose, next.token}));
=======
                return std::unexpected(wrong({Mistake::ExpectedClose, next.token}));
            }
            break;
        case Token::If:
            if (auto done = choice(sheet, depth); !done) {
                return done;
>>>>>>>
<<<<<<<

    // Read what follows the name of a cell and set the cell.
=======

    // Read a sum, or two sums that are compared.
    Done comparison(Sheet &sheet, std::size_t depth) {
        if (auto done = sum(sheet, depth); !done) {
            return done;
        }
        if (auto op = comparing(next.token)) {
            if (auto done = advance(); !done) {
                return done;
            }
            if (auto done = sum(sheet, depth); !done) {
                return done;
            }
            sheet.steps.push_back({.kind = Step::Apply, .op = *op});
            if (comparing(next.token)) {
                return std::unexpected(wrong({Mistake::ChainedComparison}));
            }
        }
        return {};
    }

    // Read what follows the name of a cell and set the cell.
>>>>>>>
<<<<<<<
        if (auto done = sum(sheet, 0); !done) {
=======
        if (auto done = comparison(sheet, 0); !done) {
>>>>>>>
=== show.cpp
<<<<<<<
    case Token::Equals:
        return out << "=";
=======
    case Token::Comma:
        return out << ",";
    case Token::Equals:
        return out << "=";
    case Token::Unequal:
        return out << "<>";
    case Token::Less:
        return out << "<";
    case Token::AtMost:
        return out << "<=";
    case Token::Greater:
        return out << ">";
    case Token::AtLeast:
        return out << ">=";
    case Token::If:
        return out << "if";
>>>>>>>
<<<<<<<
        return out << "nesting too deep";
=======
        return out << "nesting too deep";
    case Mistake::ChainedComparison:
        return out << "chained comparison";
    case Mistake::NotThreeValues:
        return out << "if needs three values";
>>>>>>>
<<<<<<<
        return out << "expected an operator but found " << mistake.token;
=======
        return out << "expected an operator but found " << mistake.token;
    case Mistake::ExpectedOpen:
        return out << "expected ( but found " << mistake.token;
    case Mistake::ExpectedComma:
        return out << "expected , but found " << mistake.token;
>>>>>>>
''',
    "go": r'''
=== eval.go
<<<<<<<
// A formula at work. The steps before next are done.
=======
// A formula at work. The steps before next are done or skipped.
>>>>>>>
<<<<<<<
// Combine two operands. Division rounds toward zero.
=======
// Give 1 for true and 0 for false.
func truth(holds bool) int64 {
	if holds {
		return 1
	}
	return 0
}

// Combine two operands. Division rounds toward zero. A comparison gives 1 or 0.
>>>>>>>
<<<<<<<
		fits = a != math.MinInt64 || b != -1
=======
		fits = a != math.MinInt64 || b != -1
	case IsEqual:
		return truth(a == b), nil
	case IsUnequal:
		return truth(a != b), nil
	case IsLess:
		return truth(a < b), nil
	case IsAtMost:
		return truth(a <= b), nil
	case IsGreater:
		return truth(a > b), nil
	case IsAtLeast:
		return truth(a >= b), nil
>>>>>>>
<<<<<<<
	for frame.next < frame.end {
=======
	for frame.next < frame.end {
		next := frame.next + 1
>>>>>>>
<<<<<<<
		}
		frame.next++
=======
		case Skip:
			next = step.target
		case SkipIfZero:
			if m.pop() == 0 {
				next = step.target
			}
		}
		frame.next = next
>>>>>>>
=== lexer.go
<<<<<<<
import "math"
=======
import (
	"bytes"
	"math"
)
>>>>>>>
<<<<<<<
	case '=':
		return Equals, true
=======
	case ',':
		return Comma, true
	case '=':
		return Equals, true
	case '<':
		return Less, true
	case '>':
		return Greater, true
	}
	return 0, false
}

// Find a token of two characters.
func pair(text []byte) (TokenKind, bool) {
	switch {
	case bytes.HasPrefix(text, []byte("<>")):
		return Unequal, true
	case bytes.HasPrefix(text, []byte("<=")):
		return AtMost, true
	case bytes.HasPrefix(text, []byte(">=")):
		return AtLeast, true
	case bytes.HasPrefix(text, []byte("if")):
		return If, true
>>>>>>>
<<<<<<<
		return Lexeme{Token{kind: End}, start, start}, nil
=======
		return Lexeme{Token{kind: End}, start, start}, nil
	}
	if kind, ok := pair(line.text[start:]); ok {
		return Lexeme{Token{kind: kind}, start, start + 2}, nil
>>>>>>>
=== model.go
<<<<<<<
	Equals
=======
	Comma
	Equals
	Unequal
	Less
	AtMost
	Greater
	AtLeast
	If
>>>>>>>
<<<<<<<
	Divide
=======
	Divide
	IsEqual
	IsUnequal
	IsLess
	IsAtMost
	IsGreater
	IsAtLeast
>>>>>>>
<<<<<<<
	Apply
)

// One step of a formula in postfix order. An operator replaces the two operands before it.
=======
	Apply
	Skip
	SkipIfZero
)

// One step of a formula in postfix order. An operator replaces the two operands before it.
// A skip goes on at a later step. SkipIfZero takes the operand before it and skips if that is 0.
>>>>>>>
<<<<<<<
	op     Operator
=======
	op     Operator
	target int
>>>>>>>
<<<<<<<
	TooDeep
=======
	TooDeep
	ChainedComparison
	NotThreeValues
>>>>>>>
<<<<<<<
	ExpectedOperator
=======
	ExpectedOperator
	ExpectedOpen
	ExpectedComma
>>>>>>>
=== parser.go
<<<<<<<
// Read a number, a cell or a sum in parentheses.
=======
// Read the parenthesis that opens at this depth.
func (r *Reader) open(depth int) error {
	if r.next.token.kind != Open {
		return r.wrong(Mistake{ExpectedOpen, r.next.token})
	}
	if depth == maxDepth {
		return r.wrong(Mistake{kind: TooDeep})
	}
	return r.advance()
}

// Read the comma after one of the first two values of an if. The start is that of the if.
func (r *Reader) comma(start int) error {
	switch r.next.token.kind {
	case Comma:
		return r.advance()
	case Close:
		return mistakeAt(r.line, start, Mistake{kind: NotThreeValues})
	default:
		return r.wrong(Mistake{ExpectedComma, r.next.token})
	}
}

// Read an if up to its last parenthesis. The steps skip the value that isn't chosen.
func (r *Reader) choice(sheet *Sheet, depth int) error {
	start := r.next.start
	if err := r.advance(); err != nil {
		return err
	}
	if err := r.open(depth); err != nil {
		return err
	}
	if err := r.comparison(sheet, depth+1); err != nil {
		return err
	}
	if err := r.comma(start); err != nil {
		return err
	}
	condition := len(sheet.steps)
	sheet.steps = append(sheet.steps, Step{kind: SkipIfZero})
	if err := r.comparison(sheet, depth+1); err != nil {
		return err
	}
	if err := r.comma(start); err != nil {
		return err
	}
	first := len(sheet.steps)
	sheet.steps = append(sheet.steps, Step{kind: Skip})
	sheet.steps[condition].target = first + 1
	if err := r.comparison(sheet, depth+1); err != nil {
		return err
	}
	sheet.steps[first].target = len(sheet.steps)
	switch r.next.token.kind {
	case Close:
		return nil
	case Comma:
		return mistakeAt(r.line, start, Mistake{kind: NotThreeValues})
	default:
		return r.wrong(Mistake{ExpectedClose, r.next.token})
	}
}

// Read a number, a cell, an if or a comparison in parentheses.
>>>>>>>
<<<<<<<
		if depth == maxDepth {
			return r.wrong(Mistake{kind: TooDeep})
		}
		if err := r.advance(); err != nil {
			return err
		}
		if err := r.sum(sheet, depth+1); err != nil {
=======
		if err := r.open(depth); err != nil {
			return err
		}
		if err := r.comparison(sheet, depth+1); err != nil {
>>>>>>>
<<<<<<<
			return r.wrong(Mistake{ExpectedClose, r.next.token})
=======
			return r.wrong(Mistake{ExpectedClose, r.next.token})
		}
	case If:
		if err := r.choice(sheet, depth); err != nil {
			return err
>>>>>>>
<<<<<<<

// Read what follows the name of a cell and set the cell.
=======

// Find the operator of a token that compares.
func comparing(token Token) (Operator, bool) {
	switch token.kind {
	case Equals:
		return IsEqual, true
	case Unequal:
		return IsUnequal, true
	case Less:
		return IsLess, true
	case AtMost:
		return IsAtMost, true
	case Greater:
		return IsGreater, true
	case AtLeast:
		return IsAtLeast, true
	}
	return 0, false
}

// Read a sum, or two sums that are compared.
func (r *Reader) comparison(sheet *Sheet, depth int) error {
	if err := r.sum(sheet, depth); err != nil {
		return err
	}
	op, ok := comparing(r.next.token)
	if !ok {
		return nil
	}
	if err := r.advance(); err != nil {
		return err
	}
	if err := r.sum(sheet, depth); err != nil {
		return err
	}
	sheet.steps = append(sheet.steps, Step{kind: Apply, op: op})
	if _, ok := comparing(r.next.token); ok {
		return r.wrong(Mistake{kind: ChainedComparison})
	}
	return nil
}

// Read what follows the name of a cell and set the cell.
>>>>>>>
<<<<<<<
	if err := r.sum(sheet, 0); err != nil {
=======
	if err := r.comparison(sheet, 0); err != nil {
>>>>>>>
=== show.go
<<<<<<<
	case Equals:
		return "="
=======
	case Comma:
		return ","
	case Equals:
		return "="
	case Unequal:
		return "<>"
	case Less:
		return "<"
	case AtMost:
		return "<="
	case Greater:
		return ">"
	case AtLeast:
		return ">="
	case If:
		return "if"
>>>>>>>
<<<<<<<
		return "nesting too deep"
=======
		return "nesting too deep"
	case ChainedComparison:
		return "chained comparison"
	case NotThreeValues:
		return "if needs three values"
>>>>>>>
<<<<<<<
		return fmt.Sprint("expected an operator but found ", mistake.token)
=======
		return fmt.Sprint("expected an operator but found ", mistake.token)
	case ExpectedOpen:
		return fmt.Sprint("expected ( but found ", mistake.token)
	case ExpectedComma:
		return fmt.Sprint("expected , but found ", mistake.token)
>>>>>>>
''',
}

CASES = {
    "compare and choose": b"A1 = 5\nB1 = if(A1 > 3, 10, 20)\nB2 = A1 = 5\nC1 = if(A1 <> 5, B1, B1 + 1)\n",
    "every comparison": "".join(f"A{i} = (1 {op} 2) * 100 + (2 {op} 2) * 10 + (3 {op} 2)\n" for i, op in enumerate(["=", "<>", "<", "<=", ">", ">="], 1)).encode(),
    "comparisons come last": b"A1 = 1 + 2 * 3 = 14 / 2\nA2 = 10 - 3 <= 6\nA3 = -1 < -2\nA4 = 2 + (3 > 2) * 5 - -(1 = 1)\nA5 = (1 < 2) < 3\n",
    "all conditions but zero": b"A1 = if(-1, 2, 3)\nA2 = if(7 - 7, 2, 3)\nA3 = if(E5, 2, 3)\nA4 = if(20, 2, 3)\n",
    "an if inside a formula or another if": b"A1 = 2 * -if(1, 3, 4) + if(0, 1, 2) * 10 - +if (1, 1, 1)\nA2=1+if(0,1,1<=2)>=if(1,2=2,3)+1\n"
                                            b"A3 = if(if(0, 1, 0), 1, if(1 < 2, if(0, 5, 6) * 2, 7) + 1)\n",
    "failures in the value that isn't chosen": b"A1 = if(1, 2, 1 / 0)\nA2 = if(0, A2, 3)\nA3 = if(B9 = 0, 0, 10 / B9)\nA4 = -if(0, 9223372036854775807 * 2, 1 = 1)\n",
    "two cells that could need each other": b"A1 = 1 + if(B1 > 5, B1, 1)\nB1 = if(C1 = 0, 7, A1)\n",
    "two cells that do need each other": b"A1 = 1 + if(B1 > 5, B1, 1)\nB1 = if(C1 = 0, A1, 7)\n",
    "a condition that fails": b"A1 = if(0, C1, 4)\nB1 = if(1 < 1 / D1, 2, B1)\nC1 = 9223372036854775807 + 1\n",
    "smallest and largest number": b"A1 = 0-9223372036854775807-1 < 9223372036854775807\nA2 = 9223372036854775807 <= -9223372036854775807 - 1\n"
                                   b"A3 = 9223372036854775807 > -9223372036854775807 - 1\nA4 = -9223372036854775807 - 1 >= 1\n",
    "a third number to compare": b"A1 = 1 = 1\nA2 = 2 * (1 < 1 + 1 = $\n",
    "too few values": b"A1 = 1\nB1 = 2 + if(if(1, 2, 3), 4) $\n",
    "too few values in an inner if": b"A1 = if(1, 2, 3 + if(4)) $\n",
    "too many values": b"A1 = 1 + if(1, if(1, 2, 3), 4, $)\n",
    "an if without values": b"A1 = if()\n",
    "a value that is missing": b"A1 = if(1, )\n",
    "an if that ends early": b"A1 = if(1, (2 = 2) 3, 4)\n",
    "an if that isn't closed": b"A1 = if(1, 2, 3\nA2 = $\n",
    "fifty open parentheses with an if": b"A1 = " + b"if(0, 1, (" * 25 + b"7" + b"))" * 25 + b"\nA2 = " + b"(" * 50 + b"if7",
    "one parenthesis too many with an if": b"A1 = " + b"(" * 49 + b"if(1, 2, if  (3))",
    "a space inside a comparison": b"A1 = 1 <> 2\nA2 = 1 < > 2\n",
    "a comparison instead of an equals sign": b"A1 <= 2\n",
    "two equals signs": b"A1 == 2\n",
    "an if at the start of a line": b"\nif(1, 2, 3)\n",
    "letters after an if": b"A1 = iff(1, 2, 3)\n",
}

TOKEN = re.compile(rb" *(?:([0-9]+)|([A-Z][0-9]*)|(if|<>|<=|>=|[-+*/(),=<>])|(\Z)|)")
COMPARE = {
    "=": lambda a, b: a == b, "<>": lambda a, b: a != b, "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
}


def tokens(line):
    """Yield the kind, the text and the column of each token. A symbol is its own kind."""
    at = 0
    while True:
        found = TOKEN.match(line, at)
        number, cell, symbol, end = (part and part.decode() for part in found.groups())
        at = found.end()
        column = at - len(number or cell or symbol or "") + 1
        if number:
            n = int(number.lstrip("0")[:20] or "0")
            if n > LARGEST:
                raise Stop("number too big", column)
            yield "number", n, column
        elif cell:
            if cell not in NAMES:
                raise Stop("no such cell", column)
            yield "cell", cell, column
        elif symbol:
            yield symbol, symbol, column
        elif end is not None:
            yield "end", "the end", column
        else:
            raise Stop("unknown character", column)


def parse(line, sheet):
    """Add one line to the sheet. A formula is a number, a cell, (operator, left, right) or ("if", condition, a, b)."""
    rest = tokens(line)
    kind, text, column = next(rest)

    def take(wanted=None, name=None):
        nonlocal kind, text, column
        if wanted and kind != wanted:
            raise Stop(f"expected {name or wanted} but found {text}", column)
        taken = text
        kind, text, column = next(rest)
        return taken

    def enter(depth):
        if kind == "(" and depth == 50:
            raise Stop("nesting too deep", column)
        take("(")

    def value(depth):
        start = column
        if kind == "(":
            enter(depth)
            inside = compared(depth + 1)
            take(")")
            return inside
        if kind == "if":
            take()
            enter(depth)
            values = [compared(depth + 1)]
            while len(values) < 3 and kind != ")":
                take(",")
                values.append(compared(depth + 1))
            if len(values) < 3 or kind == ",":
                raise Stop("if needs three values", start)
            take(")")
            return "if", *values
        return take() if kind == "cell" else take("number", "a value")

    def factor(depth):
        sign = take() if kind in ("+", "-") else "+"
        return ("-", 0, value(depth)) if sign == "-" else value(depth)

    def chain(operators, part, depth):
        left = part(depth)
        while kind in operators:
            left = take(), left, part(depth)
        return left

    def total(depth):
        return chain(("+", "-"), lambda depth: chain(("*", "/"), factor, depth), depth)

    def compared(depth):
        left = total(depth)
        if kind not in COMPARE:
            return left
        both = take(), left, total(depth)
        if kind in COMPARE:
            raise Stop("chained comparison", column)
        return both

    if kind == "end":
        return
    if kind == "cell" and text in sheet:
        raise Stop("cell already set", column)
    cell = take("cell", "a cell")
    take("=")
    formula = compared(0)
    if kind != "end":
        take("end", "an operator")
    sheet[cell] = formula


def work_out(sheet):
    """Return the value of every cell that is set."""
    values, running = {}, []

    def fail(reason):
        raise Stop(f"{running[-1]}: {reason}")

    def look_up(name):
        if name in running:
            fail("depends on itself")
        if name in sheet and name not in values:
            running.append(name)
            values[name] = run(sheet[name])
            running.pop()
        return values.get(name, 0)

    def run(formula):
        if isinstance(formula, int):
            return formula
        if isinstance(formula, str):
            return look_up(formula)
        operator, first, *others = formula
        a = run(first)
        if operator == "if":
            return run(others[0] if a else others[1])
        b = run(others[0])
        if operator in COMPARE:
            return int(COMPARE[operator](a, b))
        if operator == "/" and b == 0:
            fail("division by zero")
        n = {"+": a + b, "-": a - b, "*": a * b, "/": b and abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)}[operator]
        return n if SMALLEST <= n <= LARGEST else fail("number too big")

    return {name: look_up(name) for name in NAMES if name in sheet}


def model(data):
    sheet = {}
    for number, line in enumerate(data.split(b"\n"), 1):
        try:
            parse(line, sheet)
        except Stop as stop:
            reason, column = stop.args
            return f"line {number}: {reason} at column {column}\n", 1
    try:
        values = work_out(sheet)
    except Stop as stop:
        return f"{stop}\n", 1
    return "".join(f"{name} = {value}\n" for name, value in values.items()), 0


FAILURES = ["1 / 0", "9223372036854775807 + 1", "3 / (2 - 2)", "0 - 5000000000 * 5000000000"]
MISTAKES = [
    ["if(1, 2)", "if(3)", "if(A1 < 2)", "if(1, 2, 3, 4)", "if(0, 1, 2, $)", "if(2, 1) $"],
    ["1 < 2 < 3", "(1 = 2 <> 3)", "if(1 >= 2 = $, 1, 2)", "1 <= B1 >= if(1, 2, 3)", "if(1, 2, 3 > 2 > 1)"],
    ["if", "if 1", "if)", "if if(1, 2, 3)", "if, 2"],
    ["if(1 2, 3)", "if(1, 2 3)", "if(1", "if(1, 2", "if(1 < 2 if"],
    ["if((1, 2), 3, 4)", "if(1, 2, 3", "if(1, 2, 3 4)", "(1, 2)", "(2 >= 1"],
    ["if()", "if(, 1, 2)", "if(1,, 2)", "if(1, 2,)", "1 < = 2", "1 = <> 2", "1 <", ">= 2", "1 => 2", "1 + < 1"],
    ["1, 2", "1 if(1, 2, 3)", "if(1, 2, 3))", "1 < 2 3", "2 (1 = 1)"],
    ["iff(1, 2, 3)", "i f(1, 2, 3)", "fi", "if(1, x, 2)", "if(1, 2, 3)!", "1 <if2"],
    ["If(1, 2, 3)", "if(0, A0, 1)", "if(1, 2, 9223372036854775808)"],
]


def formula(rng, cells, own, depth=0):
    """Write a random formula. Some of its values can't be worked out, but most of them aren't chosen."""
    def value():
        kind = rng.random()
        if kind < 0.1 and depth < 2:
            return f"({formula(rng, cells, own, depth + 1)})"
        if kind < 0.35 and depth < 2:
            condition, first, second = (formula(rng, cells, own, depth + 1) for _ in range(3))
            if rng.random() < 0.5:
                holds = rng.random() < 0.5
                condition = rng.choice(["1", "-1", "2 = 2", "2 <= 2"] if holds else ["0", "3 < 2", "3 > 3", "E5"])
                if holds != (rng.random() < 0.06):
                    second = rng.choice([*FAILURES, own, own])
                else:
                    first = rng.choice([*FAILURES, own])
            return f"if({condition}, {first}, {second})"
        if kind < 0.65 and cells:
            return rng.choice(cells)
        return str(rng.choice([0, 1, 1, 2, 3, 5, 7, 12]) if rng.random() < 0.96 else rng.choice([LARGEST, 2**62, 3037000500]))

    def total():
        text = rng.choice(["", "", "", "", "-", "+"]) + value()
        for _ in range(rng.choice([0, 0, 1, 1, 2])):
            operator = rng.choice("++--**/")
            # Few of the divisors are zero.
            text += f" {operator} " + (value() if operator != "/" or rng.random() < 0.1 else str(rng.randrange(1, 9)))
        return text

    text = total()
    return f"{text} {rng.choice(list(COMPARE))} {total()}" if rng.random() < 0.3 else text


def random_case(rng):
    if rng.random() < 0.08:
        return old_case(rng)
    names = rng.sample(["A1", "A2", "A10", "B1", "B7", "C12", "D3", "H99"], rng.randrange(1, 5))
    lines = []
    for i, name in enumerate(names):
        # Most formulas only use cells further along, so there are few cycles.
        cells = names if rng.random() < 0.08 else [*names[i + 1:], rng.choice(["E5", "G1"])]
        lines.append(f"{name} = {formula(rng, cells, name)}")
    rng.shuffle(lines)
    i, kind = rng.randrange(len(lines)), rng.random()
    start = lines[i].split("=")[0] + "= "
    if kind < 0.42:
        # Put a mistake where a value can stand, or almost.
        place = rng.choice(["{}", "1 + {}", "2 * {}", "-{}", "({})", "if(1, {}, 2)", "if({}, 1, 2)", "if(0, 1, {})"])
        lines[i] = start + place.format(rng.choice(rng.choice(MISTAKES)))
    elif kind < 0.54:
        # Come close to the limit on open parentheses.
        depth = rng.choice([48, 49, 49, 50])
        inside = rng.choice(["if(1, (2), 3)", "if((1), 2, 3)", "if(0, 2, (3))", "if(0, 2, if(1, 2, 3))", "if(1, 2, 3)", "((2) = 3)"])
        lines[i] = start + "(" * depth + inside + ")" * depth
    elif kind < 0.6:
        at = rng.randrange(len(lines[i]) + 1)
        lines[i] = lines[i][:at] + rng.choice([*COMPARE, "if", "if(", ",", ")", "(", "", " ", "1", "A1"]) + lines[i][at + rng.randrange(3):]
    elif kind < 0.65:
        lines.append(rng.choice(["if(1, 2, 3)", "= 1", "<= 2", "A5 <= 2", "A5 <> 2", "A5 == 2", ", A5 = 1", f"{names[0]} = 1 < 2 < 3"]))
    text = "\n".join(lines) + rng.choice(["", "\n"])
    return (text if rng.random() < 0.7 else text.replace(" ", "")).encode()
