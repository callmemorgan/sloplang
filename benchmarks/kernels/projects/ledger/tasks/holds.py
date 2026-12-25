"""Reserve money in an account with a hold, then free it or take it out."""

from ..cases import Refused, damage, lines, perform as perform_old, random_line as random_old_line, read as read_old, show

TASK = """
Add three operations: `hold ID NAME AMOUNT`, `release ID` and `capture ID AMOUNT`.

`hold` reserves the amount in the account. `release` ends a hold and frees all of it. `capture` ends it too, but takes the amount out of the account and frees the rest. IDs look like names, and a bad one is a `bad name`. An ID may equal an account's name and can be reused after its hold ends.

Held money stays in the balance and earns interest, but can't be withdrawn, transferred or held again. If the balance covers the amount, the reason is `money is held: NAME`. Otherwise it's `not enough money: NAME`, checked at the same point.

`hold` checks for `hold already open: ID` before the account. A fourth open hold on one account is `too many holds: NAME`, even without enough money. `release` and `capture` can fail with `unknown hold: ID`, then `capture` with `more than the hold: ID`. Closing an account with open holds fails with `hold still open: ID`, whatever the balance, naming the one placed first.

All three count as operations on the hold's account. If an account has open holds, the report adds their sum after its balance: `ann 10.00 held 4.00 5`. The last line always adds the sum of all open holds: `total 12.50 held 0.00`.
"""

SOLUTION = {
    "slop": r"""
=== model.slop
<<<<<<<
// An account and an amount in cents.
=======
// The name of an account or a hold, and an amount in cents.
>>>>>>>
<<<<<<<
pub type Movement = {from:Bytes,to:Bytes,cents:u64}
=======
pub type Movement = {from:Bytes,to:Bytes,cents:u64}

// A new hold with its ID, its account and an amount in cents.
pub type Reservation = {id:Bytes,name:Bytes,cents:u64}
>>>>>>>
<<<<<<<
  | Close(Bytes)

// Why a line fails, with the name of the account if there is one to blame.
=======
  | Reserve(Reservation)
  | Release(Bytes)
  | Capture(Posting)
  | Close(Bytes)

// Why a line fails, with the name of the account or the hold if there is one to blame.
>>>>>>>
<<<<<<<
  | OverLimit(Bytes)
=======
  | MoneyHeld(Bytes)
  | OverLimit(Bytes)
  | HoldUsed(Bytes)
  | TooManyHolds(Bytes)
  | UnknownHold(Bytes)
  | OverHold(Bytes)
  | HoldOpen(Bytes)
>>>>>>>
<<<<<<<
// A closed account keeps its place in the book, with a balance of zero.
pub type Account = {name:Bytes,balance:u64,operations:usize,closed:Bool}

// All accounts in the order of opening.
pub type Book = {accounts:Vec[Account]}
=======
// Held money is part of the balance. A closed account keeps its place, with a balance of zero.
pub type Account = {name:Bytes,balance:u64,held:u64,operations:usize,closed:Bool}

// An open hold on the account at this place in the book.
pub type Hold = {id:Bytes,account:usize,cents:u64}

// All accounts in the order of opening, and all open holds in the order of placing.
pub type Book = {accounts:Vec[Account],holds:Vec[Hold]}
>>>>>>>
=== parse.slop
<<<<<<<
use model.{Posting,Movement,Operation,Reason}
=======
use model.{Posting,Movement,Reservation,Operation,Reason}
>>>>>>>
<<<<<<<
// Read the fields after open or close.
=======
// Read the fields after open, release or close.
>>>>>>>
<<<<<<<
// Read the fields after deposit or withdraw.
=======
// Read the fields after deposit, withdraw or capture.
>>>>>>>
<<<<<<<
  Ok(Movement(from,to,cents))
=======
  Ok(Movement(from,to,cents))
}

// Read the fields after hold.
fn read_reservation(in fields:Vec[Bytes])->Result[Reservation,Reason] !{} = {
  if fields.len!=4 { return Err(WrongFieldCount) }
  let id=read_name(fields[1])?
  let name=read_name(fields[2])?
  let cents=read_amount(fields[3])?
  Ok(Reservation(id,name,cents))
>>>>>>>
<<<<<<<
  if kind=="close" { return Ok(Close(read_account(fields)?)) }
=======
  if kind=="hold" { return Ok(Reserve(read_reservation(fields)?)) }
  if kind=="release" { return Ok(Release(read_account(fields)?)) }
  if kind=="capture" { return Ok(Capture(read_posting(fields)?)) }
  if kind=="close" { return Ok(Close(read_account(fields)?)) }
>>>>>>>
=== book.slop
<<<<<<<
use model.{Posting,Movement,Operation,Reason,Account,Book}
=======
use model.{Posting,Movement,Reservation,Operation,Reason,Account,Hold,Book}
>>>>>>>
<<<<<<<
fn max_accounts()->usize !{} = 100
=======
fn max_accounts()->usize !{} = 100

// An account can have this many open holds.
fn max_holds()->usize !{} = 3
>>>>>>>
<<<<<<<
// Work out the balance after money goes out.
fn debited(account:Account,cents:u64)->Result[u64,Reason] !{} = {
  if cents>account.balance { return Err(NotEnoughMoney(account.name)) }
=======
// Check that an account has this much money that isn't held.
fn check_free(account:Account,cents:u64)->Result[Unit,Reason] !{} = {
  if cents>account.balance { return Err(NotEnoughMoney(account.name)) }
  if cents>account.balance-account.held { return Err(MoneyHeld(account.name)) }
  Ok()
}

// Work out the balance after money goes out.
fn debited(account:Account,cents:u64)->Result[u64,Reason] !{} = {
  check_free(account,cents)?
>>>>>>>
<<<<<<<
// Store the new balance and count the operation.
=======
// Find an open hold by its ID.
fn find_hold(in book:Book,id:Bytes)->Result[usize,Reason] !{} = {
  for h in 0..book.holds.len {
    if book.holds[h].id==id { return Ok(h) }
  }
  Err(UnknownHold(id))
}

fn count_holds(in book:Book,account:usize)->usize !{} = {
  let mut count=0
  for h in 0..book.holds.len {
    if book.holds[h].account==account { count=count+1 }
  }
  count
}

// Store the new balance and count the operation.
>>>>>>>
<<<<<<<
  book.accounts.set(i,Account(account.name,balance,account.operations+1,account.closed))
=======
  book.accounts.set(i,Account(account.name,balance,account.held,account.operations+1,account.closed))
}

// Take out one hold and keep the others in order.
fn remove(mut holds:Vec[Hold],h:usize)->Hold = {
  let hold=holds[h]
  for i in h+1..holds.len {
    let next=holds[i]
    holds.set(i-1,next)
  }
  let last=holds.pop()
  hold
}

// End a hold. Take some of its money out of the account and free the rest.
fn end_hold(mut book:Book,h:usize,taken:u64)->Unit = {
  let hold=remove(mut book.holds,h)
  let account=book.accounts[hold.account]
  book.accounts.set(hold.account,Account(account.name,account.balance-taken,account.held-hold.cents,account.operations+1,false))
>>>>>>>
<<<<<<<
  book.accounts.push(Account(name,0,1,false))
=======
  book.accounts.push(Account(name,0,0,1,false))
>>>>>>>
<<<<<<<
fn close(mut book:Book,name:Bytes)->Result[Unit,Reason] = {
  let i=find_open(book,name)?
=======
fn reserve(mut book:Book,reservation:Reservation)->Result[Unit,Reason] = {
  match find_hold(book,reservation.id) {
    Ok(h) => { return Err(HoldUsed(reservation.id)) },
    Err(reason) => ()
  }
  let i=find_open(book,reservation.name)?
  if count_holds(book,i)==max_holds() { return Err(TooManyHolds(reservation.name)) }
  let account=book.accounts[i]
  check_free(account,reservation.cents)?
  book.accounts.set(i,Account(account.name,account.balance,account.held+reservation.cents,account.operations+1,false))
  book.holds.push(Hold(reservation.id,i,reservation.cents))
  Ok()
}

fn release(mut book:Book,id:Bytes)->Result[Unit,Reason] = {
  let h=find_hold(book,id)?
  end_hold(mut book,h,0)
  Ok()
}

fn capture(mut book:Book,posting:Posting)->Result[Unit,Reason] = {
  let h=find_hold(book,posting.name)?
  if posting.cents>book.holds[h].cents { return Err(OverHold(posting.name)) }
  end_hold(mut book,h,posting.cents)
  Ok()
}

// An account with open holds has money too, so check the holds first.
fn close(mut book:Book,name:Bytes)->Result[Unit,Reason] = {
  let i=find_open(book,name)?
  for h in 0..book.holds.len {
    if book.holds[h].account==i { return Err(HoldOpen(book.holds[h].id)) }
  }
>>>>>>>
<<<<<<<
  book.accounts.set(i,Account(name,0,account.operations+1,true))
=======
  book.accounts.set(i,Account(name,0,0,account.operations+1,true))
>>>>>>>
<<<<<<<
  Close(name) => close(mut book,name)
=======
  Reserve(reservation) => reserve(mut book,reservation),
  Release(id) => release(mut book,id),
  Capture(posting) => capture(mut book,posting),
  Close(name) => close(mut book,name)
>>>>>>>
=== report.slop
<<<<<<<
// Print one line for each account, then the total.
=======
// Add up everything that is held.
fn total_held(in book:Book)->u64 !{} = {
  let mut sum:u64=0
  for i in 0..book.accounts.len { sum=sum+book.accounts[i].held }
  sum
}

// Print one line for each account, then the totals.
>>>>>>>
<<<<<<<
    if account.closed { print_bytes("closed") } else { show(account.balance) }
=======
    if account.closed { print_bytes("closed") } else { show(account.balance) }
    if account.held>0 {
      print_bytes(" held ")
      show(account.held)
    }
>>>>>>>
<<<<<<<
  write_byte(10)
=======
  print_bytes(" held ")
  show(total_held(book))
  write_byte(10)
>>>>>>>
=== main.slop
<<<<<<<
use model.{Reason,Failure,Account,Book}
=======
use model.{Reason,Failure,Account,Hold,Book}
>>>>>>>
<<<<<<<
  OverLimit(name) => join_bytes("balance over the limit: ",name),
=======
  MoneyHeld(name) => join_bytes("money is held: ",name),
  OverLimit(name) => join_bytes("balance over the limit: ",name),
  HoldUsed(id) => join_bytes("hold already open: ",id),
  TooManyHolds(name) => join_bytes("too many holds: ",name),
  UnknownHold(id) => join_bytes("unknown hold: ",id),
  OverHold(id) => join_bytes("more than the hold: ",id),
  HoldOpen(id) => join_bytes("hold still open: ",id),
>>>>>>>
<<<<<<<
  let mut book=Book(Vec[Account]())
=======
  let mut book=Book(Vec[Account](),Vec[Hold]())
>>>>>>>
""",
    "rs": r"""
=== model.rs
<<<<<<<
// An account and an amount in cents.
=======
// The name of an account or a hold, and an amount in cents.
>>>>>>>
<<<<<<<
// What one line asks for. The rate of interest is in hundredths of a percent.
=======
// A new hold with its ID, its account and an amount in cents.
pub struct Reservation<'a> {
    pub id: &'a str,
    pub name: &'a str,
    pub cents: u64,
}

// What one line asks for. The rate of interest is in hundredths of a percent.
>>>>>>>
<<<<<<<
    Close(&'a str),
=======
    Reserve(Reservation<'a>),
    Release(&'a str),
    Capture(Posting<'a>),
    Close(&'a str),
>>>>>>>
<<<<<<<
// Why a line fails, with the name of the account if there is one to blame.
=======
// Why a line fails, with the name of the account or the hold if there is one to blame.
>>>>>>>
<<<<<<<
    OverLimit(&'a str),
=======
    MoneyHeld(&'a str),
    OverLimit(&'a str),
    HoldUsed(&'a str),
    TooManyHolds(&'a str),
    UnknownHold(&'a str),
    OverHold(&'a str),
    HoldOpen(&'a str),
>>>>>>>
<<<<<<<
// A closed account keeps its place in the book, with a balance of zero.
=======
// Held money is part of the balance. A closed account keeps its place, with a balance of zero.
>>>>>>>
<<<<<<<
    pub operations: usize,
=======
    pub held: u64,
    pub operations: usize,
>>>>>>>
<<<<<<<
// All accounts in the order of opening.
=======
// An open hold on the account at this place in the book.
pub struct Hold<'a> {
    pub id: &'a str,
    pub account: usize,
    pub cents: u64,
}

// All accounts in the order of opening, and all open holds in the order of placing.
>>>>>>>
<<<<<<<
    pub accounts: Vec<Account<'a>>,
=======
    pub accounts: Vec<Account<'a>>,
    pub holds: Vec<Hold<'a>>,
>>>>>>>
=== parse.rs
<<<<<<<
use crate::model::{Movement, Operation, Posting, Reason};
=======
use crate::model::{Movement, Operation, Posting, Reason, Reservation};
>>>>>>>
<<<<<<<
// Read the fields after open or close.
=======
// Read the fields after open, release or close.
>>>>>>>
<<<<<<<
// Read the fields after deposit or withdraw.
=======
// Read the fields after deposit, withdraw or capture.
>>>>>>>
<<<<<<<
// Read the field after interest.
=======
// Read the fields after hold.
fn read_reservation<'a>(fields: &[&'a str]) -> Result<Reservation<'a>, Reason<'a>> {
    let &[_, id, name, amount] = fields else {
        return Err(Reason::WrongFieldCount);
    };
    let id = read_name(id)?;
    let name = read_name(name)?;
    let cents = read_amount(amount)?;
    Ok(Reservation { id, name, cents })
}

// Read the field after interest.
>>>>>>>
<<<<<<<
        "close" => Ok(Operation::Close(read_account(&fields)?)),
=======
        "hold" => Ok(Operation::Reserve(read_reservation(&fields)?)),
        "release" => Ok(Operation::Release(read_account(&fields)?)),
        "capture" => Ok(Operation::Capture(read_posting(&fields)?)),
        "close" => Ok(Operation::Close(read_account(&fields)?)),
>>>>>>>
=== book.rs
<<<<<<<
use crate::model::{Account, Book, Movement, Operation, Posting, Reason};
=======
use crate::model::{Account, Book, Hold, Movement, Operation, Posting, Reason, Reservation};
>>>>>>>
<<<<<<<
const MAX_ACCOUNTS: usize = 100;
=======
const MAX_ACCOUNTS: usize = 100;

// An account can have this many open holds.
const MAX_HOLDS: usize = 3;
>>>>>>>
<<<<<<<
    // Work out the balance after money goes out.
    fn debited(&self, cents: u64) -> Result<u64, Reason<'a>> {
=======
    // Check that an account has this much money that isn't held.
    fn check_free(&self, cents: u64) -> Result<(), Reason<'a>> {
>>>>>>>
<<<<<<<
        Ok(self.balance - cents)
=======
        if cents > self.balance - self.held {
            return Err(Reason::MoneyHeld(self.name));
        }
        Ok(())
    }

    // Work out the balance after money goes out.
    fn debited(&self, cents: u64) -> Result<u64, Reason<'a>> {
        self.check_free(cents)?;
        Ok(self.balance - cents)
>>>>>>>
<<<<<<<
    // Store the new balance and count the operation.
=======
    // Find an open hold by its ID.
    fn find_hold(&self, id: &'a str) -> Result<usize, Reason<'a>> {
        self.holds
            .iter()
            .position(|hold| hold.id == id)
            .ok_or(Reason::UnknownHold(id))
    }

    fn count_holds(&self, account: usize) -> usize {
        self.holds
            .iter()
            .filter(|hold| hold.account == account)
            .count()
    }

    // Store the new balance and count the operation.
>>>>>>>
<<<<<<<
        account.balance = balance;
=======
        account.balance = balance;
        account.operations += 1;
    }

    // End a hold. Take some of its money out of the account and free the rest.
    fn end_hold(&mut self, h: usize, taken: u64) {
        let hold = self.holds.remove(h);
        let account = &mut self.accounts[hold.account];
        account.balance -= taken;
        account.held -= hold.cents;
>>>>>>>
<<<<<<<
            operations: 1,
=======
            held: 0,
            operations: 1,
>>>>>>>
<<<<<<<
    fn close(&mut self, name: &'a str) -> Result<(), Reason<'a>> {
        let i = self.find_open(name)?;
=======
    fn reserve(&mut self, reservation: Reservation<'a>) -> Result<(), Reason<'a>> {
        if self.find_hold(reservation.id).is_ok() {
            return Err(Reason::HoldUsed(reservation.id));
        }
        let i = self.find_open(reservation.name)?;
        if self.count_holds(i) == MAX_HOLDS {
            return Err(Reason::TooManyHolds(reservation.name));
        }
        let account = &mut self.accounts[i];
        account.check_free(reservation.cents)?;
        account.held += reservation.cents;
        account.operations += 1;
        self.holds.push(Hold {
            id: reservation.id,
            account: i,
            cents: reservation.cents,
        });
        Ok(())
    }

    fn release(&mut self, id: &'a str) -> Result<(), Reason<'a>> {
        let h = self.find_hold(id)?;
        self.end_hold(h, 0);
        Ok(())
    }

    fn capture(&mut self, posting: Posting<'a>) -> Result<(), Reason<'a>> {
        let h = self.find_hold(posting.name)?;
        if posting.cents > self.holds[h].cents {
            return Err(Reason::OverHold(posting.name));
        }
        self.end_hold(h, posting.cents);
        Ok(())
    }

    // An account with open holds has money too, so check the holds first.
    fn close(&mut self, name: &'a str) -> Result<(), Reason<'a>> {
        let i = self.find_open(name)?;
        if let Some(hold) = self.holds.iter().find(|hold| hold.account == i) {
            return Err(Reason::HoldOpen(hold.id));
        }
>>>>>>>
<<<<<<<
            Operation::Close(name) => self.close(name),
=======
            Operation::Reserve(reservation) => self.reserve(reservation),
            Operation::Release(id) => self.release(id),
            Operation::Capture(posting) => self.capture(posting),
            Operation::Close(name) => self.close(name),
>>>>>>>
=== report.rs
<<<<<<<
// Print one line for each account, then the total.
=======
// Add up everything that is held.
fn total_held(book: &Book) -> u64 {
    book.accounts.iter().map(|account| account.held).sum()
}

// Print one line for each account, then the totals.
>>>>>>>
<<<<<<<
        let balance = if account.closed {
=======
        let mut balance = if account.closed {
>>>>>>>
<<<<<<<
        println!("{} {balance} {}", account.name, account.operations);
    }
    println!("total {}", show(total(book)));
=======
        if account.held > 0 {
            balance += &format!(" held {}", show(account.held));
        }
        println!("{} {balance} {}", account.name, account.operations);
    }
    println!(
        "total {} held {}",
        show(total(book)),
        show(total_held(book))
    );
>>>>>>>
=== main.rs
<<<<<<<
            Reason::OverLimit(name) => write!(f, "balance over the limit: {name}"),
=======
            Reason::MoneyHeld(name) => write!(f, "money is held: {name}"),
            Reason::OverLimit(name) => write!(f, "balance over the limit: {name}"),
            Reason::HoldUsed(id) => write!(f, "hold already open: {id}"),
            Reason::TooManyHolds(name) => write!(f, "too many holds: {name}"),
            Reason::UnknownHold(id) => write!(f, "unknown hold: {id}"),
            Reason::OverHold(id) => write!(f, "more than the hold: {id}"),
            Reason::HoldOpen(id) => write!(f, "hold still open: {id}"),
>>>>>>>
""",
    "cpp": r"""
=== model.hpp
<<<<<<<
// An account and an amount in cents.
=======
// The name of an account or a hold, and an amount in cents.
>>>>>>>
<<<<<<<
    std::string_view from, to;
=======
    std::string_view from, to;
    std::uint64_t cents;
};

// A new hold with its ID, its account and an amount in cents.
struct Reservation {
    std::string_view id, name;
>>>>>>>
<<<<<<<
struct Close {
=======
struct Reserve {
    Reservation reservation;
};
struct Release {
    std::string_view id;
};
struct Capture {
    Posting posting;
};
struct Close {
>>>>>>>
<<<<<<<
using Operation = std::variant<Open, Deposit, Withdraw, Transfer, Interest, Close>;

// Why a line fails, with the name of the account if there is one to blame.
=======
using Operation =
    std::variant<Open, Deposit, Withdraw, Transfer, Interest, Reserve, Release, Capture, Close>;

// Why a line fails, with the name of the account or the hold if there is one to blame.
>>>>>>>
<<<<<<<
        OverLimit,
=======
        MoneyHeld,
        OverLimit,
        HoldUsed,
        TooManyHolds,
        UnknownHold,
        OverHold,
        HoldOpen,
>>>>>>>
<<<<<<<
// A closed account keeps its place in the book, with a balance of zero.
=======
// Held money is part of the balance. A closed account keeps its place, with a balance of zero.
>>>>>>>
<<<<<<<
    std::size_t operations;
=======
    std::uint64_t held;
    std::size_t operations;
>>>>>>>
<<<<<<<
// All accounts in the order of opening.
struct Book {
    std::vector<Account> accounts;
=======
// An open hold on the account at this place in the book.
struct Hold {
    std::string_view id;
    std::size_t account;
    std::uint64_t cents;
};

// All accounts in the order of opening, and all open holds in the order of placing.
struct Book {
    std::vector<Account> accounts;
    std::vector<Hold> holds;
>>>>>>>
=== parse.cpp
<<<<<<<
// Read the fields after open or close.
=======
// Read the fields after open, release or close.
>>>>>>>
<<<<<<<
// Read the fields after deposit or withdraw.
=======
// Read the fields after deposit, withdraw or capture.
>>>>>>>
<<<<<<<
// Read the field after interest.
=======
// Read the fields after hold.
static std::expected<Reservation, Reason> read_reservation(const Fields &fields) {
    if (fields.size() != 4) {
        return std::unexpected(Reason{Reason::WrongFieldCount});
    }
    auto id = read_name(fields[1]);
    if (!id) {
        return std::unexpected(id.error());
    }
    auto name = read_name(fields[2]);
    if (!name) {
        return std::unexpected(name.error());
    }
    auto cents = read_amount(fields[3]);
    if (!cents) {
        return std::unexpected(cents.error());
    }
    return Reservation{*id, *name, *cents};
}

// Read the field after interest.
>>>>>>>
<<<<<<<
    if (kind == "close") {
=======
    if (kind == "hold") {
        return read_reservation(fields).transform(
            [](auto reservation) { return Reserve{reservation}; });
    }
    if (kind == "release") {
        return read_account(fields).transform([](auto id) { return Release{id}; });
    }
    if (kind == "capture") {
        return read_posting(fields).transform([](auto posting) { return Capture{posting}; });
    }
    if (kind == "close") {
>>>>>>>
=== book.cpp
<<<<<<<
// Work out the balance after money comes in.
=======
// An account can have this many open holds.
static constexpr std::size_t max_holds = 3;

// Work out the balance after money comes in.
>>>>>>>
<<<<<<<
// Work out the balance after money goes out.
static std::expected<std::uint64_t, Reason> debited(const Account &account, std::uint64_t cents) {
    if (cents > account.balance) {
        return std::unexpected(Reason{Reason::NotEnoughMoney, account.name});
=======
// Check that an account has this much money that isn't held.
static std::expected<void, Reason> check_free(const Account &account, std::uint64_t cents) {
    if (cents > account.balance) {
        return std::unexpected(Reason{Reason::NotEnoughMoney, account.name});
    }
    if (cents > account.balance - account.held) {
        return std::unexpected(Reason{Reason::MoneyHeld, account.name});
    }
    return {};
}

// Work out the balance after money goes out.
static std::expected<std::uint64_t, Reason> debited(const Account &account, std::uint64_t cents) {
    if (auto free = check_free(account, cents); !free) {
        return std::unexpected(free.error());
>>>>>>>
<<<<<<<
// Store the new balance and count the operation.
=======
// Find an open hold by its ID.
static std::expected<std::size_t, Reason> find_hold(const Book &book, std::string_view id) {
    for (std::size_t h = 0; h < book.holds.size(); ++h) {
        if (book.holds[h].id == id) {
            return h;
        }
    }
    return std::unexpected(Reason{Reason::UnknownHold, id});
}

static std::size_t count_holds(const Book &book, std::size_t account) {
    std::size_t count = 0;
    for (const Hold &hold : book.holds) {
        if (hold.account == account) {
            ++count;
        }
    }
    return count;
}

// Store the new balance and count the operation.
>>>>>>>
<<<<<<<
    account.balance = balance;
=======
    account.balance = balance;
    ++account.operations;
}

// End a hold. Take some of its money out of the account and free the rest.
static void end_hold(Book &book, std::size_t h, std::uint64_t taken) {
    Hold hold = book.holds[h];
    book.holds.erase(book.holds.begin() + h);
    Account &account = book.accounts[hold.account];
    account.balance -= taken;
    account.held -= hold.cents;
>>>>>>>
<<<<<<<
    book.accounts.push_back({.name = name, .balance = 0, .operations = 1, .closed = false});
=======
    book.accounts.push_back(
        {.name = name, .balance = 0, .held = 0, .operations = 1, .closed = false});
>>>>>>>
<<<<<<<
static std::expected<void, Reason> close(Book &book, std::string_view name) {
    auto i = find_open(book, name);
    if (!i) {
        return std::unexpected(i.error());
=======
static std::expected<void, Reason> reserve(Book &book, const Reservation &reservation) {
    if (find_hold(book, reservation.id)) {
        return std::unexpected(Reason{Reason::HoldUsed, reservation.id});
    }
    auto i = find_open(book, reservation.name);
    if (!i) {
        return std::unexpected(i.error());
    }
    if (count_holds(book, *i) == max_holds) {
        return std::unexpected(Reason{Reason::TooManyHolds, reservation.name});
    }
    Account &account = book.accounts[*i];
    if (auto free = check_free(account, reservation.cents); !free) {
        return std::unexpected(free.error());
    }
    account.held += reservation.cents;
    ++account.operations;
    book.holds.push_back({.id = reservation.id, .account = *i, .cents = reservation.cents});
    return {};
}

static std::expected<void, Reason> release(Book &book, std::string_view id) {
    auto h = find_hold(book, id);
    if (!h) {
        return std::unexpected(h.error());
    }
    end_hold(book, *h, 0);
    return {};
}

static std::expected<void, Reason> capture(Book &book, const Posting &posting) {
    auto h = find_hold(book, posting.name);
    if (!h) {
        return std::unexpected(h.error());
    }
    if (posting.cents > book.holds[*h].cents) {
        return std::unexpected(Reason{Reason::OverHold, posting.name});
    }
    end_hold(book, *h, posting.cents);
    return {};
}

// An account with open holds has money too, so check the holds first.
static std::expected<void, Reason> close(Book &book, std::string_view name) {
    auto i = find_open(book, name);
    if (!i) {
        return std::unexpected(i.error());
    }
    for (const Hold &hold : book.holds) {
        if (hold.account == *i) {
            return std::unexpected(Reason{Reason::HoldOpen, hold.id});
        }
>>>>>>>
<<<<<<<
        [&](const Close &request) { return close(book, request.name); },
=======
        [&](const Reserve &request) { return reserve(book, request.reservation); },
        [&](const Release &request) { return release(book, request.id); },
        [&](const Capture &request) { return capture(book, request.posting); },
        [&](const Close &request) { return close(book, request.name); },
>>>>>>>
=== report.hpp
<<<<<<<
// Print one line for each account, then the total.
=======
// Print one line for each account, then the totals.
>>>>>>>
=== report.cpp
<<<<<<<
#include <print>
=======
#include <format>
#include <print>
>>>>>>>
<<<<<<<
void print_report(const Book &book) {
=======
// Add up everything that is held.
static std::uint64_t total_held(const Book &book) {
    std::uint64_t sum = 0;
    for (const Account &account : book.accounts) {
        sum += account.held;
    }
    return sum;
}

void print_report(const Book &book) {
>>>>>>>
<<<<<<<
        std::println("{} {} {}", account.name, balance, account.operations);
    }
    std::println("total {}", show(total(book)));
=======
        if (account.held > 0) {
            balance += std::format(" held {}", show(account.held));
        }
        std::println("{} {} {}", account.name, balance, account.operations);
    }
    std::println("total {} held {}", show(total(book)), show(total_held(book)));
>>>>>>>
=== main.cpp
<<<<<<<
    case Reason::OverLimit:
        return std::format("balance over the limit: {}", reason.name);
=======
    case Reason::MoneyHeld:
        return std::format("money is held: {}", reason.name);
    case Reason::OverLimit:
        return std::format("balance over the limit: {}", reason.name);
    case Reason::HoldUsed:
        return std::format("hold already open: {}", reason.name);
    case Reason::TooManyHolds:
        return std::format("too many holds: {}", reason.name);
    case Reason::UnknownHold:
        return std::format("unknown hold: {}", reason.name);
    case Reason::OverHold:
        return std::format("more than the hold: {}", reason.name);
    case Reason::HoldOpen:
        return std::format("hold still open: {}", reason.name);
>>>>>>>
""",
    "go": r"""
=== model.go
<<<<<<<
// An account and an amount in cents.
=======
// The name of an account or a hold, and an amount in cents.
>>>>>>>
<<<<<<<
// What one line asks for. The rate of interest is in hundredths of a percent.
=======
// A new hold with its ID, its account and an amount in cents.
type Reservation struct {
	id, name string
	cents    uint64
}

// What one line asks for. The rate of interest is in hundredths of a percent.
>>>>>>>
<<<<<<<
type Close struct{ name string }
=======
type Reserve struct{ Reservation }
type Release struct{ id string }
type Capture struct{ Posting }
type Close struct{ name string }
>>>>>>>
<<<<<<<
func (Close) isOperation()    {}
=======
func (Reserve) isOperation()  {}
func (Release) isOperation()  {}
func (Capture) isOperation()  {}
func (Close) isOperation()    {}
>>>>>>>
<<<<<<<
	OverLimit
=======
	MoneyHeld
	OverLimit
	HoldUsed
	TooManyHolds
	UnknownHold
	OverHold
	HoldOpen
>>>>>>>
<<<<<<<
// Why a line fails, with the name of the account if there is one to blame.
=======
// Why a line fails, with the name of the account or the hold if there is one to blame.
>>>>>>>
<<<<<<<
// A closed account keeps its place in the book, with a balance of zero.
=======
// Held money is part of the balance. A closed account keeps its place, with a balance of zero.
>>>>>>>
<<<<<<<
	operations int
=======
	held       uint64
	operations int
>>>>>>>
<<<<<<<
// All accounts in the order of opening.
type Book struct {
	accounts []Account
=======
// An open hold on the account at this place in the book.
type Hold struct {
	id      string
	account int
	cents   uint64
}

// All accounts in the order of opening, and all open holds in the order of placing.
type Book struct {
	accounts []Account
	holds    []Hold
>>>>>>>
=== parse.go
<<<<<<<
// Read the fields after open or close.
=======
// Read the fields after open, release or close.
>>>>>>>
<<<<<<<
// Read the fields after deposit or withdraw.
=======
// Read the fields after deposit, withdraw or capture.
>>>>>>>
<<<<<<<
// Read the field after interest.
=======
// Read the fields after hold.
func readReservation(fields []string) (Reservation, error) {
	if len(fields) != 4 {
		return Reservation{}, Reason{kind: WrongFieldCount}
	}
	id, err := readName(fields[1])
	if err != nil {
		return Reservation{}, err
	}
	name, err := readName(fields[2])
	if err != nil {
		return Reservation{}, err
	}
	cents, err := readAmount(fields[3])
	if err != nil {
		return Reservation{}, err
	}
	return Reservation{id, name, cents}, nil
}

// Read the field after interest.
>>>>>>>
<<<<<<<
	case "close":
=======
	case "hold":
		reservation, err := readReservation(fields)
		return Reserve{reservation}, err
	case "release":
		id, err := readAccount(fields)
		return Release{id}, err
	case "capture":
		posting, err := readPosting(fields)
		return Capture{posting}, err
	case "close":
>>>>>>>
=== book.go
<<<<<<<
package main
=======
package main

import "slices"
>>>>>>>
<<<<<<<
const maxAccounts = 100
=======
const maxAccounts = 100

// An account can have this many open holds.
const maxHolds = 3
>>>>>>>
<<<<<<<
// Work out the balance after money goes out.
func (account Account) debited(cents uint64) (uint64, error) {
	if cents > account.balance {
		return 0, Reason{NotEnoughMoney, account.name}
=======
// Check that an account has this much money that isn't held.
func (account Account) checkFree(cents uint64) error {
	if cents > account.balance {
		return Reason{NotEnoughMoney, account.name}
	}
	if cents > account.balance-account.held {
		return Reason{MoneyHeld, account.name}
	}
	return nil
}

// Work out the balance after money goes out.
func (account Account) debited(cents uint64) (uint64, error) {
	if err := account.checkFree(cents); err != nil {
		return 0, err
>>>>>>>
<<<<<<<
// Store the new balance and count the operation.
=======
// Find an open hold by its ID.
func (book *Book) findHold(id string) (int, error) {
	for h, hold := range book.holds {
		if hold.id == id {
			return h, nil
		}
	}
	return 0, Reason{UnknownHold, id}
}

func (book *Book) countHolds(account int) int {
	count := 0
	for _, hold := range book.holds {
		if hold.account == account {
			count++
		}
	}
	return count
}

// Store the new balance and count the operation.
>>>>>>>
<<<<<<<
	account.balance = balance
=======
	account.balance = balance
	account.operations++
}

// End a hold. Take some of its money out of the account and free the rest.
func (book *Book) endHold(h int, taken uint64) {
	hold := book.holds[h]
	book.holds = slices.Delete(book.holds, h, h+1)
	account := &book.accounts[hold.account]
	account.balance -= taken
	account.held -= hold.cents
>>>>>>>
<<<<<<<
func (book *Book) close(name string) error {
	i, err := book.findOpen(name)
	if err != nil {
		return err
=======
func (book *Book) reserve(reservation Reservation) error {
	if _, err := book.findHold(reservation.id); err == nil {
		return Reason{HoldUsed, reservation.id}
	}
	i, err := book.findOpen(reservation.name)
	if err != nil {
		return err
	}
	if book.countHolds(i) == maxHolds {
		return Reason{TooManyHolds, reservation.name}
	}
	account := &book.accounts[i]
	if err := account.checkFree(reservation.cents); err != nil {
		return err
	}
	account.held += reservation.cents
	account.operations++
	book.holds = append(book.holds, Hold{reservation.id, i, reservation.cents})
	return nil
}

func (book *Book) release(id string) error {
	h, err := book.findHold(id)
	if err != nil {
		return err
	}
	book.endHold(h, 0)
	return nil
}

func (book *Book) capture(posting Posting) error {
	h, err := book.findHold(posting.name)
	if err != nil {
		return err
	}
	if posting.cents > book.holds[h].cents {
		return Reason{OverHold, posting.name}
	}
	book.endHold(h, posting.cents)
	return nil
}

// An account with open holds has money too, so check the holds first.
func (book *Book) close(name string) error {
	i, err := book.findOpen(name)
	if err != nil {
		return err
	}
	for _, hold := range book.holds {
		if hold.account == i {
			return Reason{HoldOpen, hold.id}
		}
>>>>>>>
<<<<<<<
	case Close:
=======
	case Reserve:
		return book.reserve(operation.Reservation)
	case Release:
		return book.release(operation.id)
	case Capture:
		return book.capture(operation.Posting)
	case Close:
>>>>>>>
=== report.go
<<<<<<<
// Print one line for each account, then the total.
=======
// Add up everything that is held.
func totalHeld(book *Book) uint64 {
	sum := uint64(0)
	for _, account := range book.accounts {
		sum += account.held
	}
	return sum
}

// Print one line for each account, then the totals.
>>>>>>>
<<<<<<<
		fmt.Println(account.name, balance, account.operations)
	}
	fmt.Println("total", show(total(book)))
=======
		if account.held > 0 {
			balance += " held " + show(account.held)
		}
		fmt.Println(account.name, balance, account.operations)
	}
	fmt.Println("total", show(total(book)), "held", show(totalHeld(book)))
>>>>>>>
=== main.go
<<<<<<<
	case OverLimit:
		return "balance over the limit: " + reason.name
=======
	case MoneyHeld:
		return "money is held: " + reason.name
	case OverLimit:
		return "balance over the limit: " + reason.name
	case HoldUsed:
		return "hold already open: " + reason.name
	case TooManyHolds:
		return "too many holds: " + reason.name
	case UnknownHold:
		return "unknown hold: " + reason.name
	case OverHold:
		return "more than the hold: " + reason.name
	case HoldOpen:
		return "hold still open: " + reason.name
>>>>>>>
""",
}

CASES = {
    "every new operation": lines("open ann", "deposit ann 20.00", "hold rent ann 8.00", "hold food ann 5.00", "capture rent 6.50", "release food"),
    "held money in the report": lines("open ann", "open bob", "open cy", "close cy", "deposit ann 20.00", "deposit bob 3.05", "hold rent ann 8.00",
                                      "hold food ann 0.05", "hold tea bob 3.05", "", "# June", "withdraw ann 1.95"),
    "interest on held money": lines("open a", "deposit a 100.00", "hold x a 100.00", "interest 1.25", "withdraw a 1.25", "interest 0.00"),
    "one cent of held money": lines("open a", "deposit a 10.00", "hold x a 4.00", "withdraw a 6.00", "withdraw a 0.01"),
    "more than the balance": lines("open a", "deposit a 10.00", "hold x a 4.00", "withdraw a 10.01"),
    "transfer of held money": lines("open a", "open b", "deposit a 5.00", "deposit b 1000000000000.00", "hold x a 5.00", "transfer a b 5.00"),
    "receiver before the money": lines("open a", "open b", "close b", "deposit a 5.00", "hold b a 5.00", "transfer a b 5.00"),
    "transfer to an account with a hold": lines("open a", "open b", "deposit a 5.00", "deposit b 1.00", "hold x b 1.00", "transfer a b 5.00",
                                                "transfer b a 5.00", "transfer b a 0.01"),
    "held twice": lines("open a", "deposit a 5.00", "hold x a 3.00", "hold y a 2.00", "capture x 1.00", "hold x a 2.00", "hold z a 4.00"),
    "hold more than the balance": lines("open a", "deposit a 5.00", "hold x a 5.00", "hold y a 5.01"),
    "ID still in use": lines("open a", "deposit a 5.00", "hold x a 1.00", "hold x nobody 1.00"),
    "ID in use on a full account": lines("open a", "deposit a 5.00", "hold x a 1.00", "hold y a 1.00", "hold z a 1.00", "hold y a 1.00"),
    "ID used again": lines("open a", "open b", "deposit a 5.00", "deposit b 7.00", "hold b a 5.00", "capture b 5.00", "hold b b 6.00", "release b",
                           "hold b b 7.00", "close a"),
    "hold in a closed account": lines("open a", "close a", "hold a a 1.00"),
    "ended holds make room": lines("open a", "open b", "deposit a 9.00", "deposit b 9.00", "hold x a 1.00", "hold y a 1.00", "hold z a 1.00",
                                   "hold w b 1.00", "release y", "hold y a 1.00", "capture x 1.00", "hold x a 6.00"),
    "fourth hold": lines("open a", "deposit a 3.00", "hold x a 1.00", "hold y a 1.00", "hold z a 1.00", "hold w a 9.00"),
    "more than the hold": lines("open a", "deposit a 5.00", "hold x a 1.00", "hold y a 2.00", "capture y 2.00", "capture x 1.01"),
    "released twice": lines("open a", "deposit a 5.00", "hold x a 1.00", "release x", "release x"),
    "capture without a hold": lines("open a", "deposit a 5.00", "capture a 1.00"),
    "close with holds": lines("open a", "open b", "deposit a 5.00", "deposit b 5.00", "hold v b 1.00", "hold x a 1.00", "hold y a 1.00",
                              "hold z a 1.00", "release x", "hold x a 1.00", "close a"),
    "close after the holds": lines("open a", "deposit a 5.00", "hold x a 4.00", "capture x 4.00", "withdraw a 1.00", "close a", "open b",
                                   "deposit b 1.00", "hold x b 0.01", "release x", "close b"),
    "highest balance": lines("open a", "deposit a 1000000000000.00", "hold x a 999999999999.99", "hold y a 0.01", "interest 0.00", "deposit a 0.01"),
    "capture nothing": lines("capture x 0.00"),
    "bad ID": lines("hold tooloooooooong B 0"),
    "fields": lines("open a", "deposit a 1.00", "hold x a 1.00", "release x 1.00"),
}
ALIKE = {b"hold": b"transfer", b"release": b"close", b"capture": b"deposit"}  # Old operations with the same fields.
HOLDS = 3


def read(line):
    word, space, rest = line.partition(b" ")
    kind, values = read_old(ALIKE.get(word, word) + space + rest)
    return word.decode() if word in ALIKE else kind, values


def held(holds, account):
    return sum(cents for name, cents in holds.values() if name == account)


def perform(accounts, holds, kind, values):
    """Carry out one operation. An ID leads to an account and an amount, in the order of placing."""
    if kind in ("release", "capture"):
        key, taken = values if kind == "capture" else (*values, 0)
        if key not in holds:
            raise Refused(f"unknown hold: {key}")
        if taken > holds[key][1]:
            raise Refused(f"more than the hold: {key}")
        name, _ = holds.pop(key)
        accounts[name] = (accounts[name][0] - taken, accounts[name][1] + 1)
        return
    if kind == "hold":
        key, name, cents = values
        if key in holds:
            raise Refused(f"hold already open: {key}")
        # A hold needs what a withdrawal needs, except that too many holds come before the money.
        if [other for other, _ in holds.values()].count(name) == HOLDS:
            raise Refused(f"too many holds: {name}")
        balance = accounts.get(name, (0,))[0]
        perform(accounts, holds, "withdraw", [name, cents])
        accounts[name] = (balance, accounts[name][1])
        holds[key] = (name, cents)
        return
    if kind == "close":
        for key, (name, _) in holds.items():
            if name == values[0]:
                raise Refused(f"hold still open: {key}")
    after, failure = dict(accounts), None
    try:
        perform_old(after, kind, values)
    except Refused as refused:
        failure = refused
    # Of the old errors, only the receiver's limit comes after the sender's money.
    if kind in ("withdraw", "transfer") and (not failure or str(failure).startswith("balance over the limit")):
        if values[-1] > accounts[values[0]][0] - held(holds, values[0]):
            raise Refused(f"money is held: {values[0]}")
    if failure:
        raise failure
    accounts.update(after)


def model(data):
    accounts, holds = {}, {}
    for number, line in enumerate(data.split(b"\n"), 1):
        if line and not line.startswith(b"#"):
            try:
                perform(accounts, holds, *read(line))
            except Refused as refused:
                return f"line {number}: {refused}\n", 1
    rows = [f"{name} {'closed' if balance is None else show(balance)}{f' held {show(held(holds, name))}' if held(holds, name) else ''} {count}\n"
            for name, (balance, count) in accounts.items()]
    sums = sum(balance or 0 for balance, _ in accounts.values()), sum(cents for _, cents in holds.values())
    return "".join(rows) + "total {} held {}\n".format(*map(show, sums)), 0


def random_line(rng, accounts, holds):
    """Write a line that often succeeds. Come close to the limits, and use the same few IDs again."""
    names = [name for name, (balance, _) in accounts.items() if balance]
    if not names or rng.random() < 0.3:
        return random_old_line(rng, accounts)
    ids = ["x", "rent", "food", "ann", "bob", "twelveletter"]
    if rng.random() < 0.35:
        key = rng.choice([*holds] * 3 + ids)
        name, cents = holds.get(key, (rng.choice(names), 100))
        amount = show(rng.choice([cents, cents + 1, rng.randrange(1, cents + 1)]))
        return rng.choice([f"release {key}", f"capture {key} {amount}", f"capture {key} {amount}", f"close {name}"])
    name = rng.choice([*names, names[0], names[0], rng.choice([*accounts, "nobody"])])
    balance = accounts.get(name, (0,))[0] or 0
    free = balance - held(holds, name)
    amount = show(max(rng.choice([free, free + 1, balance, balance + 1, *(rng.randrange(1, free // 2 + 2) for _ in range(8))]), 1))
    if rng.random() < 0.75:
        return f"hold {rng.choice(ids)} {name} {amount}"
    others = [other for other in names if other != name]
    return rng.choice([f"withdraw {name} {amount}", f"transfer {name} {rng.choice(others or names)} {amount}"])


def random_case(rng):
    """Collect lines that succeed, then look for one that fails for the wanted reason. An empty reason means any."""
    wanted = rng.choice([None] * 2 + [""] * 3 + ["too many"] * 5 + ["hold already", "money is held", "not enough", "unknown hold", "more than", "hold still"])
    accounts, holds, made, length = {}, {}, [], rng.randrange(4, 20)
    for _ in range(200):
        line = random_line(rng, accounts, holds)
        if rng.random() < 0.05:
            line = damage(rng, line)
        after = dict(accounts), dict(holds)
        try:
            perform(*after, *read(line.encode()))
        except Refused as refused:
            if wanted is None or not str(refused).startswith(wanted):
                continue
            # Something after the first error shows whether the program really stops.
            made += [line, *(random_line(rng, accounts, holds) for _ in range(rng.choice([0, 0, 2])))]
            break
        if len(made) < length:
            accounts, holds = after
            made.append(line)
            if rng.random() < 0.05:
                made.append(rng.choice(["", "# note"]))
        elif wanted is None:
            break
    return "\n".join(made).encode() + rng.choice([b"", b"\n"])
