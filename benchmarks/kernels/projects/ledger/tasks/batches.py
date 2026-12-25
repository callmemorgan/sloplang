"""Group operations of the ledger into batches, which are kept or undone as a whole."""

from ..cases import Refused, damage, lines, perform, random_line, read, report

TASK = """
Add batches. Three new operations take no fields: `begin` starts a batch, `commit` ends it and keeps its changes, and `rollback` ends it and undoes them. If the number of fields is right, `begin` inside a batch fails with `batch already open`, and the others fail with `no open batch` outside one.

An error inside a batch doesn't stop the program, but undoes everything since `begin`, including operation counts and opened or closed accounts. The batch stays open until the next correct `commit` or `rollback`, which just ends it. Until then, lines are only read. One that can't be read (`unknown operation`, `wrong number of fields` or a bad field) is another error of the batch. All others, even `begin`, do nothing.

If the input ends inside a batch without errors, it is undone with the error `missing commit` on the line of its `begin`.

First print all errors inside batches, in input order, like `batch 3, line 5: bad amount`, with the lines of `begin` and the error. They make the exit status 1, but accounts and total still follow. An error outside a batch still stops the program, and its line replaces the accounts and total.

A committed batch counts as one operation for every account that any of its lines counts for, even one opened in it.
"""
SOLUTION = {
    "slop": r'''
=== model.slop
<<<<<<<
  | Close(Bytes)
=======
  | Close(Bytes)
  | Begin
  | Commit
  | Rollback
>>>>>>>
<<<<<<<
  | NotEmpty(Bytes)

// The first line that fails. Lines count from one.
pub type Failure = {line:usize,reason:Reason}
=======
  | NotEmpty(Bytes)
  | BatchOpen
  | NoBatch
  | MissingCommit

// A line that fails. Lines count from one.
pub type Failure = {line:usize,reason:Reason}

// A failure inside a batch, with the line where that batch begins.
pub type Mistake = {begin:usize,failure:Failure}

// An open batch. After its first failure, it only waits for its end.
pub type Batch = {begin:usize,failed:Bool}
>>>>>>>
<<<<<<<
// All accounts in the order of opening.
pub type Book = {accounts:Vec[Account]}
=======
// All accounts in the order of opening, now and before the last batch, and all mistakes so far.
pub type Book = {accounts:Vec[Account],saved:Vec[Account],mistakes:Vec[Mistake]}
>>>>>>>
=== parse.slop
<<<<<<<
}

// Read a line that holds an operation.
=======
}

// Read a line that has nothing after the operation.
fn read_alone(in fields:Vec[Bytes],operation:Operation)->Result[Operation,Reason] !{} = {
  if fields.len!=1 { return Err(WrongFieldCount) }
  Ok(operation)
}

// Read a line that holds an operation.
>>>>>>>
<<<<<<<
  if kind=="close" { return Ok(Close(read_account(fields)?)) }
=======
  if kind=="close" { return Ok(Close(read_account(fields)?)) }
  if kind=="begin" { return read_alone(fields,Begin) }
  if kind=="commit" { return read_alone(fields,Commit) }
  if kind=="rollback" { return read_alone(fields,Rollback) }
>>>>>>>
=== book.slop
<<<<<<<
use model.{Posting,Movement,Operation,Reason,Account,Book}
use money.{max_balance,interest}
use std.option.{Option,is_some}
=======
use model.{Posting,Movement,Operation,Reason,Failure,Mistake,Batch,Account,Book}
use money.{max_balance,interest}
use std.option.{Option,is_some,is_none}
use std.vec.{extend}
>>>>>>>
<<<<<<<
// Carry out an operation. One that fails changes nothing.
pub fn apply(mut book:Book,operation:Operation)->Result[Unit,Reason] = match operation {
  Open(name) => open(mut book,name),
  Deposit(posting) => deposit(mut book,posting),
  Withdraw(posting) => withdraw(mut book,posting),
  Transfer(movement) => transfer(mut book,movement),
  Interest(rate) => add_interest(mut book,rate),
  Close(name) => close(mut book,name)
}
=======
// Start a batch and save the accounts, in case it has to be undone.
fn begin(mut book:Book,mut batch:Option[Batch],line:usize)->Result[Unit,Reason] = {
  if is_some(batch) { return Err(BatchOpen) }
  book.saved.clear()
  extend(mut book.saved,book.accounts)
  batch=Some(Batch(line,false))
  Ok()
}

// End a batch and keep its changes. It counts as one operation for each account that it touched.
fn commit(mut book:Book,mut batch:Option[Batch])->Result[Unit,Reason] = {
  if is_none(batch) { return Err(NoBatch) }
  for i in 0..book.accounts.len {
    let account=book.accounts[i]
    let before=if i<book.saved.len then book.saved[i].operations else 0
    if account.operations>before {
      book.accounts.set(i,Account(account.name,account.balance,before+1,account.closed))
    }
  }
  batch=None
  Ok()
}

// End a batch and go back to the accounts before it.
fn rollback(mut book:Book,mut batch:Option[Batch])->Result[Unit,Reason] = {
  if is_none(batch) { return Err(NoBatch) }
  book.accounts.clear()
  extend(mut book.accounts,book.saved)
  batch=None
  Ok()
}

// Undo the open batch after a failure, but leave it open. Outside a batch, return the failure.
pub fn undo(mut book:Book,mut batch:Option[Batch],failure:Failure)->Result[Unit,Failure] = match batch {
  Some(current) => {
    book.accounts.clear()
    extend(mut book.accounts,book.saved)
    batch=Some(Batch(current.begin,true))
    book.mistakes.push(Mistake(current.begin,failure))
    Ok()
  },
  None => Err(failure)
}

// After a failure in a batch, only the end of the batch counts.
fn is_skipped(batch:Option[Batch],operation:Operation)->Bool !{} = match batch {
  Some(current) => current.failed && operation!=Commit && operation!=Rollback,
  None => false
}

// Carry out the operation on a line. One that fails changes nothing.
pub fn apply(mut book:Book,mut batch:Option[Batch],line:usize,operation:Operation)->Result[Unit,Reason] = {
  if is_skipped(batch,operation) { return Ok() }
  match operation {
    Open(name) => open(mut book,name),
    Deposit(posting) => deposit(mut book,posting),
    Withdraw(posting) => withdraw(mut book,posting),
    Transfer(movement) => transfer(mut book,movement),
    Interest(rate) => add_interest(mut book,rate),
    Close(name) => close(mut book,name),
    Begin => begin(mut book,mut batch,line),
    Commit => commit(mut book,mut batch),
    Rollback => rollback(mut book,mut batch)
  }
}
>>>>>>>
=== main.slop
<<<<<<<
use book.{apply}
use model.{Reason,Failure,Account,Book}
use parse.{read_operation}
use report.{print_report}
=======
use book.{undo,apply}
use model.{Reason,Failure,Mistake,Batch,Account,Book}
use parse.{read_operation}
use report.{print_report}
use std.option.{Option}
>>>>>>>
<<<<<<<
  NotEmpty(name) => join_bytes("balance is not zero: ",name)
=======
  NotEmpty(name) => join_bytes("balance is not zero: ",name),
  BatchOpen => "batch already open",
  NoBatch => "no open batch",
  MissingCommit => "missing commit"
}

fn print_failure(failure:Failure)->Unit = {
  print_bytes("line ")
  write_num(failure.line)
  print_bytes(": ")
  print_line(describe(failure.reason))
>>>>>>>
<<<<<<<
fn run_line(mut book:Book,line:Bytes)->Result[Unit,Reason] = {
  if line.len==0 || line[0]==35 { return Ok() }
  let operation=read_operation(line)?
  apply(mut book,operation)
}

// Carry out all lines in order. Stop at the first one that fails.
fn run(src:Bytes)->Result[Book,Failure] = {
  let mut book=Book(Vec[Account]())
=======
fn run_line(mut book:Book,mut batch:Option[Batch],line:usize,text:Bytes)->Result[Unit,Reason] = {
  if text.len==0 || text[0]==35 { return Ok() }
  let operation=read_operation(text)?
  apply(mut book,mut batch,line,operation)
}

// Carry out all lines in order. Stop at the first one that fails outside a batch.
fn run(mut book:Book,src:Bytes)->Result[Unit,Failure] = {
  let mut batch:Option[Batch]=None
>>>>>>>
<<<<<<<
    match run_line(mut book,src[start..end]) {
      Ok => (),
      Err(reason) => { return Err(Failure(line,reason)) }
=======
    match run_line(mut book,mut batch,line,src[start..end]) {
      Ok => (),
      Err(reason) => { undo(mut book,mut batch,Failure(line,reason))? }
>>>>>>>
<<<<<<<
  Ok(move(book))
}

fn main(in src:[u8])->usize = match run(src) {
  Ok(book) => {
    print_report(book)
    0
  },
  Err(failure) => {
    print_bytes("line ")
    write_num(failure.line)
    print_bytes(": ")
    print_line(describe(failure.reason))
    1
=======
  match batch {
    Some(last) => if last.failed then Ok() else undo(mut book,mut batch,Failure(last.begin,MissingCommit)),
    None => Ok()
  }
}

fn main(in src:[u8])->usize = {
  let mut book=Book(Vec[Account](),Vec[Account](),Vec[Mistake]())
  let done=run(mut book,src)
  for i in 0..book.mistakes.len {
    let mistake=book.mistakes[i]
    print_bytes("batch ")
    write_num(mistake.begin)
    print_bytes(", ")
    print_failure(mistake.failure)
  }
  match done {
    Ok => {
      print_report(book)
      if book.mistakes.len==0 then 0 else 1
    },
    Err(failure) => {
      print_failure(failure)
      1
    }
>>>>>>>
''',
    "rs": r'''
=== model.rs
<<<<<<<
    Close(&'a str),
=======
    Close(&'a str),
    Begin,
    Commit,
    Rollback,
>>>>>>>
<<<<<<<
}

// The first line that fails. Lines count from one.
=======
    BatchOpen,
    NoBatch,
    MissingCommit,
}

// A line that fails. Lines count from one.
>>>>>>>
<<<<<<<
// A closed account keeps its place in the book, with a balance of zero.
=======
// A failure inside a batch, with the line where that batch begins.
pub struct Mistake<'a> {
    pub begin: usize,
    pub failure: Failure<'a>,
}

// An open batch. After its first failure, it only waits for its end.
pub struct Batch {
    pub begin: usize,
    pub failed: bool,
}

// A closed account keeps its place in the book, with a balance of zero.
#[derive(Clone)]
>>>>>>>
<<<<<<<
// All accounts in the order of opening.
=======
// All accounts in the order of opening, now and before the last batch, and all mistakes so far.
>>>>>>>
<<<<<<<
    pub accounts: Vec<Account<'a>>,
=======
    pub accounts: Vec<Account<'a>>,
    pub saved: Vec<Account<'a>>,
    pub batch: Option<Batch>,
    pub mistakes: Vec<Mistake<'a>>,
>>>>>>>
=== parse.rs
<<<<<<<
}

// Read a line that holds an operation.
=======
}

// Read a line that has nothing after the operation.
fn read_alone<'a>(
    fields: &[&'a str],
    operation: Operation<'a>,
) -> Result<Operation<'a>, Reason<'a>> {
    if fields.len() != 1 {
        return Err(Reason::WrongFieldCount);
    }
    Ok(operation)
}

// Read a line that holds an operation.
>>>>>>>
<<<<<<<
        "close" => Ok(Operation::Close(read_account(&fields)?)),
=======
        "close" => Ok(Operation::Close(read_account(&fields)?)),
        "begin" => read_alone(&fields, Operation::Begin),
        "commit" => read_alone(&fields, Operation::Commit),
        "rollback" => read_alone(&fields, Operation::Rollback),
>>>>>>>
=== book.rs
<<<<<<<
use crate::model::{Account, Book, Movement, Operation, Posting, Reason};
=======
use crate::model::{Account, Batch, Book, Failure, Mistake, Movement, Operation, Posting, Reason};
>>>>>>>
<<<<<<<
    // Carry out an operation. One that fails changes nothing.
    pub fn apply(&mut self, operation: Operation<'a>) -> Result<(), Reason<'a>> {
=======
    // Start a batch and save the accounts, in case it has to be undone.
    fn begin(&mut self, line: usize) -> Result<(), Reason<'a>> {
        if self.batch.is_some() {
            return Err(Reason::BatchOpen);
        }
        self.saved.clone_from(&self.accounts);
        self.batch = Some(Batch {
            begin: line,
            failed: false,
        });
        Ok(())
    }

    // End a batch and keep its changes. It counts as one operation for each account that it touched.
    fn commit(&mut self) -> Result<(), Reason<'a>> {
        if self.batch.is_none() {
            return Err(Reason::NoBatch);
        }
        for (i, account) in self.accounts.iter_mut().enumerate() {
            let before = self.saved.get(i).map_or(0, |saved| saved.operations);
            account.operations = account.operations.min(before + 1);
        }
        self.batch = None;
        Ok(())
    }

    // End a batch and go back to the accounts before it.
    fn rollback(&mut self) -> Result<(), Reason<'a>> {
        if self.batch.is_none() {
            return Err(Reason::NoBatch);
        }
        self.accounts.clone_from(&self.saved);
        self.batch = None;
        Ok(())
    }

    // Undo the open batch after a failure, but leave it open. Outside a batch, return the failure.
    pub fn undo(&mut self, failure: Failure<'a>) -> Result<(), Failure<'a>> {
        let Some(batch) = &mut self.batch else {
            return Err(failure);
        };
        self.accounts.clone_from(&self.saved);
        batch.failed = true;
        self.mistakes.push(Mistake {
            begin: batch.begin,
            failure,
        });
        Ok(())
    }

    // After a failure in a batch, only the end of the batch counts.
    fn is_skipped(&self, operation: &Operation) -> bool {
        self.batch.as_ref().is_some_and(|batch| batch.failed)
            && !matches!(operation, Operation::Commit | Operation::Rollback)
    }

    // Carry out the operation on a line. One that fails changes nothing.
    pub fn apply(&mut self, line: usize, operation: Operation<'a>) -> Result<(), Reason<'a>> {
        if self.is_skipped(&operation) {
            return Ok(());
        }
>>>>>>>
<<<<<<<
            Operation::Close(name) => self.close(name),
=======
            Operation::Close(name) => self.close(name),
            Operation::Begin => self.begin(line),
            Operation::Commit => self.commit(),
            Operation::Rollback => self.rollback(),
>>>>>>>
=== main.rs
<<<<<<<
use model::{Book, Failure, Reason};
=======
use model::{Book, Failure, Mistake, Reason};
>>>>>>>
<<<<<<<
            Reason::NotEmpty(name) => write!(f, "balance is not zero: {name}"),
=======
            Reason::NotEmpty(name) => write!(f, "balance is not zero: {name}"),
            Reason::BatchOpen => write!(f, "batch already open"),
            Reason::NoBatch => write!(f, "no open batch"),
            Reason::MissingCommit => write!(f, "missing commit"),
>>>>>>>
<<<<<<<
// Carry out one line. Empty lines and comments do nothing.
fn run_line<'a>(book: &mut Book<'a>, line: &'a str) -> Result<(), Reason<'a>> {
    if line.is_empty() || line.starts_with('#') {
        return Ok(());
    }
    book.apply(read_operation(line)?)
}

// Carry out all lines in order. Stop at the first one that fails.
fn run(src: &str) -> Result<Book<'_>, Failure<'_>> {
    let mut book = Book::default();
    for (line, text) in (1..).zip(src.split('\n')) {
        run_line(&mut book, text).map_err(|reason| Failure { line, reason })?;
    }
    Ok(book)
=======
impl fmt::Display for Failure<'_> {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        write!(f, "line {}: {}", self.line, self.reason)
    }
}

// Carry out one line. Empty lines and comments do nothing.
fn run_line<'a>(book: &mut Book<'a>, line: usize, text: &'a str) -> Result<(), Reason<'a>> {
    if text.is_empty() || text.starts_with('#') {
        return Ok(());
    }
    book.apply(line, read_operation(text)?)
}

// Carry out all lines in order. Stop at the first one that fails outside a batch.
fn run<'a>(book: &mut Book<'a>, src: &'a str) -> Result<(), Failure<'a>> {
    for (line, text) in (1..).zip(src.split('\n')) {
        if let Err(reason) = run_line(book, line, text) {
            book.undo(Failure { line, reason })?;
        }
    }
    if let Some(batch) = &book.batch
        && !batch.failed
    {
        let line = batch.begin;
        let reason = Reason::MissingCommit;
        book.undo(Failure { line, reason })?;
    }
    Ok(())
>>>>>>>
<<<<<<<
    match run(&String::from_utf8_lossy(&input)) {
        Ok(book) => {
            print_report(&book);
            ExitCode::SUCCESS
        }
        Err(failure) => {
            println!("line {}: {}", failure.line, failure.reason);
            ExitCode::FAILURE
        }
=======
    let input = String::from_utf8_lossy(&input);
    let mut book = Book::default();
    let done = run(&mut book, &input);
    for Mistake { begin, failure } in &book.mistakes {
        println!("batch {begin}, {failure}");
    }
    if let Err(failure) = done {
        println!("{failure}");
        return ExitCode::FAILURE;
    }
    print_report(&book);
    if book.mistakes.is_empty() {
        ExitCode::SUCCESS
    } else {
        ExitCode::FAILURE
>>>>>>>
''',
    "cpp": r'''
=== model.hpp
<<<<<<<
#include <cstdint>
=======
#include <cstdint>
#include <optional>
>>>>>>>
<<<<<<<
};

// What one line asks for. The rate of interest is in hundredths of a percent.
using Operation = std::variant<Open, Deposit, Withdraw, Transfer, Interest, Close>;
=======
};
struct Begin {};
struct Commit {};
struct Rollback {};

// What one line asks for. The rate of interest is in hundredths of a percent.
using Operation =
    std::variant<Open, Deposit, Withdraw, Transfer, Interest, Close, Begin, Commit, Rollback>;
>>>>>>>
<<<<<<<
        NotEmpty,
=======
        NotEmpty,
        BatchOpen,
        NoBatch,
        MissingCommit,
>>>>>>>
<<<<<<<
// The first line that fails. Lines count from one.
=======
// A line that fails. Lines count from one.
>>>>>>>
<<<<<<<
    Reason reason;
=======
    Reason reason;
};

// A failure inside a batch, with the line where that batch begins.
struct Mistake {
    std::size_t begin;
    Failure failure;
};

// An open batch. After its first failure, it only waits for its end.
struct Batch {
    std::size_t begin;
    bool failed;
>>>>>>>
<<<<<<<
// All accounts in the order of opening.
struct Book {
    std::vector<Account> accounts;
=======
// All accounts in the order of opening, now and before the last batch, and all mistakes so far.
struct Book {
    std::vector<Account> accounts;
    std::vector<Account> saved;
    std::optional<Batch> batch;
    std::vector<Mistake> mistakes;
>>>>>>>
=== parse.cpp
<<<<<<<
}

std::expected<Operation, Reason> read_operation(std::string_view line) {
=======
}

// Read a line that has nothing after the operation.
static std::expected<Operation, Reason> read_alone(const Fields &fields, Operation operation) {
    if (fields.size() != 1) {
        return std::unexpected(Reason{Reason::WrongFieldCount});
    }
    return operation;
}

std::expected<Operation, Reason> read_operation(std::string_view line) {
>>>>>>>
<<<<<<<
    }
    return std::unexpected(Reason{Reason::UnknownOperation});
=======
    }
    if (kind == "begin") {
        return read_alone(fields, Begin{});
    }
    if (kind == "commit") {
        return read_alone(fields, Commit{});
    }
    if (kind == "rollback") {
        return read_alone(fields, Rollback{});
    }
    return std::unexpected(Reason{Reason::UnknownOperation});
>>>>>>>
=== book.hpp
<<<<<<<
#include <expected>

// Carry out an operation. One that fails changes nothing.
std::expected<void, Reason> apply(Book &book, const Operation &operation);
=======
#include <cstddef>
#include <expected>

// Undo the open batch after a failure, but leave it open. Outside a batch, return the failure.
std::expected<void, Failure> undo(Book &book, const Failure &failure);

// Carry out the operation on a line. One that fails changes nothing.
std::expected<void, Reason> apply(Book &book, std::size_t line, const Operation &operation);
>>>>>>>
=== book.cpp
<<<<<<<
#include "money.hpp"

#include <cstddef>
=======
#include "money.hpp"

#include <algorithm>
#include <cstddef>
>>>>>>>
<<<<<<<
}

template <class... Cases> struct Overloaded : Cases... {
=======
}

// Start a batch and save the accounts, in case it has to be undone.
static std::expected<void, Reason> begin(Book &book, std::size_t line) {
    if (book.batch) {
        return std::unexpected(Reason{Reason::BatchOpen});
    }
    book.saved = book.accounts;
    book.batch = Batch{.begin = line, .failed = false};
    return {};
}

// End a batch and keep its changes. It counts as one operation for each account that it touched.
static std::expected<void, Reason> commit(Book &book) {
    if (!book.batch) {
        return std::unexpected(Reason{Reason::NoBatch});
    }
    for (std::size_t i = 0; i < book.accounts.size(); ++i) {
        std::size_t before = i < book.saved.size() ? book.saved[i].operations : 0;
        Account &account = book.accounts[i];
        account.operations = std::min(account.operations, before + 1);
    }
    book.batch.reset();
    return {};
}

// End a batch and go back to the accounts before it.
static std::expected<void, Reason> rollback(Book &book) {
    if (!book.batch) {
        return std::unexpected(Reason{Reason::NoBatch});
    }
    book.accounts = book.saved;
    book.batch.reset();
    return {};
}

std::expected<void, Failure> undo(Book &book, const Failure &failure) {
    if (!book.batch) {
        return std::unexpected(failure);
    }
    book.accounts = book.saved;
    book.batch->failed = true;
    book.mistakes.push_back({.begin = book.batch->begin, .failure = failure});
    return {};
}

// After a failure in a batch, only the end of the batch counts.
static bool is_skipped(const Book &book, const Operation &operation) {
    return book.batch && book.batch->failed && !std::holds_alternative<Commit>(operation) &&
           !std::holds_alternative<Rollback>(operation);
}

template <class... Cases> struct Overloaded : Cases... {
>>>>>>>
<<<<<<<
std::expected<void, Reason> apply(Book &book, const Operation &operation) {
=======
std::expected<void, Reason> apply(Book &book, std::size_t line, const Operation &operation) {
    if (is_skipped(book, operation)) {
        return {};
    }
>>>>>>>
<<<<<<<
        [&](const Close &request) { return close(book, request.name); },
=======
        [&](const Close &request) { return close(book, request.name); },
        [&](const Begin &) { return begin(book, line); },
        [&](const Commit &) { return commit(book); },
        [&](const Rollback &) { return rollback(book); },
>>>>>>>
=== main.cpp
<<<<<<<
        return std::format("balance is not zero: {}", reason.name);
=======
        return std::format("balance is not zero: {}", reason.name);
    case Reason::BatchOpen:
        return "batch already open";
    case Reason::NoBatch:
        return "no open batch";
    case Reason::MissingCommit:
        return "missing commit";
>>>>>>>
<<<<<<<
// Carry out one line. Empty lines and comments do nothing.
static std::expected<void, Reason> run_line(Book &book, std::string_view line) {
    if (line.empty() || line[0] == '#') {
        return {};
    }
    return read_operation(line).and_then(
        [&](const Operation &operation) { return apply(book, operation); });
}

// Carry out all lines in order. Stop at the first one that fails.
static std::expected<Book, Failure> run(std::string_view src) {
    Book book;
    std::size_t line = 1;
    for (auto text : std::views::split(src, '\n')) {
        auto done = run_line(book, std::string_view(text));
        if (!done) {
            return std::unexpected(Failure{line, done.error()});
=======
static void print_failure(const Failure &failure) {
    std::println("line {}: {}", failure.line, describe(failure.reason));
}

// Carry out one line. Empty lines and comments do nothing.
static std::expected<void, Reason> run_line(Book &book, std::size_t line, std::string_view text) {
    if (text.empty() || text[0] == '#') {
        return {};
    }
    return read_operation(text).and_then(
        [&](const Operation &operation) { return apply(book, line, operation); });
}

// Carry out all lines in order. Stop at the first one that fails outside a batch.
static std::expected<void, Failure> run(Book &book, std::string_view src) {
    std::size_t line = 1;
    for (auto text : std::views::split(src, '\n')) {
        auto done = run_line(book, line, std::string_view(text));
        if (!done) {
            auto undone = undo(book, {line, done.error()});
            if (!undone) {
                return undone;
            }
>>>>>>>
<<<<<<<
    return book;
=======
    if (book.batch && !book.batch->failed) {
        return undo(book, {book.batch->begin, {Reason::MissingCommit}});
    }
    return {};
>>>>>>>
<<<<<<<
    auto book = run(input);
    if (!book) {
        std::println("line {}: {}", book.error().line, describe(book.error().reason));
        return 1;
    }
    print_report(*book);
=======
    Book book;
    auto done = run(book, input);
    for (const Mistake &mistake : book.mistakes) {
        std::print("batch {}, ", mistake.begin);
        print_failure(mistake.failure);
    }
    if (!done) {
        print_failure(done.error());
        return 1;
    }
    print_report(book);
    return book.mistakes.empty() ? 0 : 1;
>>>>>>>
''',
    "go": r'''
=== model.go
<<<<<<<
type Close struct{ name string }
=======
type Close struct{ name string }
type Begin struct{}
type Commit struct{}
type Rollback struct{}
>>>>>>>
<<<<<<<
func (Close) isOperation()    {}
=======
func (Close) isOperation()    {}
func (Begin) isOperation()    {}
func (Commit) isOperation()   {}
func (Rollback) isOperation() {}
>>>>>>>
<<<<<<<
	NotEmpty
=======
	NotEmpty
	BatchOpen
	NoBatch
	MissingCommit
>>>>>>>
<<<<<<<
// The first line that fails. Lines count from one.
=======
// A line that fails. Lines count from one.
>>>>>>>
<<<<<<<
	reason error
=======
	reason error
}

// A failure inside a batch, with the line where that batch begins.
type Mistake struct {
	begin   int
	failure Failure
}

// An open batch. After its first failure, it only waits for its end.
type Batch struct {
	begin  int
	failed bool
>>>>>>>
<<<<<<<
// All accounts in the order of opening.
type Book struct {
	accounts []Account
=======
// All accounts in the order of opening, now and before the last batch, and all mistakes so far.
type Book struct {
	accounts []Account
	saved    []Account
	batch    *Batch
	mistakes []Mistake
>>>>>>>
=== parse.go
<<<<<<<
}

// Read a line that holds an operation.
=======
}

// Read a line that has nothing after the operation.
func readAlone(fields []string, operation Operation) (Operation, error) {
	if len(fields) != 1 {
		return nil, Reason{kind: WrongFieldCount}
	}
	return operation, nil
}

// Read a line that holds an operation.
>>>>>>>
<<<<<<<
		return Close{name}, err
=======
		return Close{name}, err
	case "begin":
		return readAlone(fields, Begin{})
	case "commit":
		return readAlone(fields, Commit{})
	case "rollback":
		return readAlone(fields, Rollback{})
>>>>>>>
=== book.go
<<<<<<<
package main
=======
package main

import "slices"
>>>>>>>
<<<<<<<
// Carry out an operation. One that fails changes nothing.
func (book *Book) apply(operation Operation) error {
=======
// Start a batch and save the accounts, in case it has to be undone.
func (book *Book) begin(line int) error {
	if book.batch != nil {
		return Reason{kind: BatchOpen}
	}
	book.saved = slices.Clone(book.accounts)
	book.batch = &Batch{begin: line}
	return nil
}

// End a batch and keep its changes. It counts as one operation for each account that it touched.
func (book *Book) commit() error {
	if book.batch == nil {
		return Reason{kind: NoBatch}
	}
	for i := range book.accounts {
		before := 0
		if i < len(book.saved) {
			before = book.saved[i].operations
		}
		account := &book.accounts[i]
		account.operations = min(account.operations, before+1)
	}
	book.batch = nil
	return nil
}

// End a batch and go back to the accounts before it.
func (book *Book) rollback() error {
	if book.batch == nil {
		return Reason{kind: NoBatch}
	}
	book.accounts = slices.Clone(book.saved)
	book.batch = nil
	return nil
}

// Undo the open batch after a failure, but leave it open. Outside a batch, return the failure.
func (book *Book) undo(failure Failure) error {
	if book.batch == nil {
		return failure
	}
	book.accounts = slices.Clone(book.saved)
	book.batch.failed = true
	book.mistakes = append(book.mistakes, Mistake{book.batch.begin, failure})
	return nil
}

// After a failure in a batch, only the end of the batch counts.
func (book *Book) isSkipped(operation Operation) bool {
	if book.batch == nil || !book.batch.failed {
		return false
	}
	switch operation.(type) {
	case Commit, Rollback:
		return false
	}
	return true
}

// Carry out the operation on a line. One that fails changes nothing.
func (book *Book) apply(line int, operation Operation) error {
	if book.isSkipped(operation) {
		return nil
	}
>>>>>>>
<<<<<<<
		return book.close(operation.name)
=======
		return book.close(operation.name)
	case Begin:
		return book.begin(line)
	case Commit:
		return book.commit()
	case Rollback:
		return book.rollback()
>>>>>>>
=== main.go
<<<<<<<
		return "balance is not zero: " + reason.name
=======
		return "balance is not zero: " + reason.name
	case BatchOpen:
		return "batch already open"
	case NoBatch:
		return "no open batch"
	case MissingCommit:
		return "missing commit"
>>>>>>>
<<<<<<<
func runLine(book *Book, line string) error {
	if line == "" || line[0] == '#' {
		return nil
	}
	operation, err := readOperation(line)
=======
func runLine(book *Book, line int, text string) error {
	if text == "" || text[0] == '#' {
		return nil
	}
	operation, err := readOperation(text)
>>>>>>>
<<<<<<<
	return book.apply(operation)
}

// Carry out all lines in order. Stop at the first one that fails.
func run(src string) (*Book, error) {
	book := &Book{}
	for i, line := range strings.Split(src, "\n") {
		if err := runLine(book, line); err != nil {
			return nil, Failure{i + 1, err}
		}
	}
	return book, nil
=======
	return book.apply(line, operation)
}

// Carry out all lines in order. Stop at the first one that fails outside a batch.
func run(book *Book, src string) error {
	for i, text := range strings.Split(src, "\n") {
		if err := runLine(book, i+1, text); err != nil {
			if err := book.undo(Failure{i + 1, err}); err != nil {
				return err
			}
		}
	}
	if book.batch != nil && !book.batch.failed {
		return book.undo(Failure{book.batch.begin, Reason{kind: MissingCommit}})
	}
	return nil
>>>>>>>
<<<<<<<
	book, err := run(string(input))
=======
	book := &Book{}
	err = run(book, string(input))
	for _, mistake := range book.mistakes {
		fmt.Printf("batch %d, %v\n", mistake.begin, mistake.failure)
	}
>>>>>>>
<<<<<<<
	printReport(book)
=======
	printReport(book)
	if len(book.mistakes) > 0 {
		os.Exit(1)
	}
>>>>>>>
''',
}

CASES = {
    "a committed batch": lines("open ann", "begin", "deposit ann 5.00", "open bob", "transfer ann bob 2.00", "commit", "withdraw bob 0.50"),
    "a rollback on purpose": lines("open ann", "deposit ann 5.00", "begin", "withdraw ann 1.00", "open bob", "rollback", "withdraw ann 2.00"),
    "an error undoes the batch": lines("open ann", "deposit ann 5.00", "", "begin", "withdraw ann 1.00", "open bob", "withdraw bob 1.00", "commit",
                                       "deposit ann 0.10"),
    "nothing after the error is carried out": lines("open a", "begin", "deposit a 1.00", "open a", "deposit a 2.00", "open b", "withdraw c 1.00", "commit"),
    "unreadable lines after the error": lines("open a", "begin", "close b", "deposit a", "deposit A 1.00", "# deposit", "", "interest 100.01", "Commit",
                                              "deposit a 0.00", "rollback"),
    "begin inside a batch": lines("begin", "open a", "# next", "begin", "open b", "begin", "commit", "open c"),
    "a commit too many": lines("open a", "begin", "begin", "deposit a 1.00", "commit", "commit", "deposit a 1.00"),
    "commit without a batch": lines("open a", "commit"),
    "rollback without a batch": lines("open a", "begin", "commit", "rollback"),
    "no commit": lines("open a", "", "begin", "deposit a 1.00", "open b"),
    "no commit after an error": lines("open a", "begin", "deposit b 1.00", "deposit a 1.00", "# end", ""),
    "an error outside after one inside": lines("open a", "begin", "close b", "commit", "deposit a 1.00", "withdraw a 1.01", "begin"),
    "a field after commit": lines("open a", "begin", "deposit a 1.00", "commit now", "deposit a 2.00", "commit ", "rollback", "deposit a 4.00"),
    "a field after begin": lines("open a", "begin", "deposit a 1.00", "begin 2", "commit", "deposit a 4.00", "begin 3"),
    "a field after rollback": lines("open a", "rollback a"),
    "a batch counts once": lines("open a", "open b", "open c", "deposit a 1.00", "begin", "transfer a b 1.00", "transfer b a 1.00", "deposit b 0.20", "commit",
                                 "deposit b 0.05"),
    "interest in a batch": lines("open a", "open b", "close b", "deposit a 0.50", "begin", "interest 1.00", "open c", "interest 1.00", "commit",
                                 "interest 1.00"),
    "opened and closed in a batch": lines("begin", "open a", "deposit a 1.00", "withdraw a 1.00", "close a", "commit", "begin", "commit", "open a"),
    "undone accounts": lines("open a", "begin", "open b", "close a", "rollback", "deposit a 1.00", "open b", "begin", "close b", "close a", "commit",
                             "close b"),
    "several batches": lines("begin", "open a", "commit", "begin", "deposit a 1.00", "deposit b 1.00", "rollback", "begin", "deposit a 2.00", "commit", "begin",
                             "withdraw a 2.01", "commit"),
    "limits in a batch": lines("open a", "open b", "deposit a 1.00", "deposit b 1000000000000.00", "begin", "withdraw a 0.01", "interest 0.01", "commit",
                               "begin", "withdraw b 0.01", "transfer a b 0.01", "commit"),
    "carriage return after commit": b"open a\nbegin\ndeposit a 1.00\ncommit\r\ncommit",
}


def understand(line):
    kind, *fields = line.split(b" ")
    if kind not in (b"begin", b"commit", b"rollback"):
        return read(line)
    if fields:
        raise Refused("wrong number of fields")
    return kind.decode(), []


def batch(accounts, begin, rest):
    """Take the lines of one batch. Return the accounts after it and all of its errors."""
    changed, errors = dict(accounts), []
    for number, line in rest:
        try:
            kind, values = understand(line)
            if kind == "commit" and not errors:
                # The number goes up by at most one. An account without a number before the batch had none.
                return {name: (balance, min(count, accounts.get(name, (0, 0))[1] + 1)) for name, (balance, count) in changed.items()}, []
            if kind in ("commit", "rollback"):
                return accounts, errors
            if errors:
                continue
            if kind == "begin":
                raise Refused("batch already open")
            perform(changed, kind, values)
        except Refused as refused:
            errors.append((number, refused))
    return accounts, errors or [(begin, "missing commit")]


def model(data):
    accounts, printed = {}, ""
    rest = iter([(number, line) for number, line in enumerate(data.split(b"\n"), 1) if line and not line.startswith(b"#")])
    for number, line in rest:
        try:
            kind, values = understand(line)
            if kind in ("commit", "rollback"):
                raise Refused("no open batch")
            if kind == "begin":
                accounts, errors = batch(accounts, number, rest)
                printed += "".join(f"batch {number}, line {at}: {reason}\n" for at, reason in errors)
            else:
                perform(accounts, kind, values)
        except Refused as refused:
            return f"{printed}line {number}: {refused}\n", 1
    return printed + report(accounts), 1 if printed else 0


def random_case(rng):
    accounts, saved, failed, made = {}, None, False, []
    for _ in range(rng.randrange(4, 22)):
        line, chance = random_line(rng, accounts), rng.random()
        if saved is None and chance < 0.35:
            line = "begin"
        elif saved is None and chance < 0.37:
            line = rng.choice(["commit", "rollback"])
        elif saved is not None and chance < 0.28:
            line = rng.choices(["commit", "rollback", "begin"], [7, 3, 1])[0]
        elif saved is not None and chance < 0.31:
            line = rng.choice([f"withdraw {rng.choice([*accounts, 'nobody'])} 1000000000000.00", "interest 100.00", "close ann", "open ann"])
        if rng.random() < (0.01 if saved is None else 0.25 if failed else 0.02):
            line = rng.choice([damage(rng, line), "commit x", "rollback ", "begin 1", " commit", "close Bob", "deposit ann 0.00", "interest 100.01"])
        made.append(line.encode())
        if rng.random() < 0.08:
            made.append(rng.choice([b"", b"# commit", b"#"]))
        if line in ("commit", "rollback") and saved is not None:
            accounts, saved, failed = accounts if line == "commit" else saved, None, False
        elif line == "begin" and saved is None:
            saved = dict(accounts)
        elif not failed:
            try:
                kind, values = understand(line.encode())
                if kind in ("begin", "commit", "rollback"):
                    raise Refused
                perform(accounts, kind, values)
            except Refused:
                if saved is not None:
                    accounts, failed = dict(saved), True
                elif rng.random() < 0.7:
                    break
    if saved is not None and rng.random() < 0.6:
        made.append(b"commit")
    return b"\n".join(made) + rng.choice([b"", b"\n"])
