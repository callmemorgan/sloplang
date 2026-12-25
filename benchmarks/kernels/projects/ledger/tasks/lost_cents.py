"""Three planted mistakes: unseen fractions of cents pile up, transfers ignore the receiver's limit, and closed accounts still get interest."""

from ..cases import LIMIT, Refused, lines, model, perform, random_case as old_case, read, show  # The rules of the project are the right ones.

TASK = """
People complain about the ledger. There may be several mistakes, and one mistake may cause more than one complaint. Please fix them all.

- After `interest 1.00`, two accounts both showed 0.30, but the total was 0.61.
- An account showed 0.61, but withdrawing 0.61 failed.
- All accounts were closed, but the total was 0.01.
- `interest 0.00` failed because of a balance over the limit, although it adds nothing.
- The number at the end of a closed account's line went on growing.

These are the rules:

Interest is worked out for each open account by itself. The exact interest, not the new balance, is rounded to the nearest cent, and an exact half goes to the even cent. So 1.00 percent adds 0.00 to 0.50 and 0.02 to 1.50. Nothing smaller than a cent is ever kept. The total is the sum of the balances shown. Only an account with exactly 0.00 can be closed.

No operation may bring a balance over 1000000000000.00. A line that would do so fails with the existing message. A transfer checks the sender's money before the receiver's limit.

The number counts every operation that names the account, including open and close, and every interest while the account was open, even if it added nothing.

Everything else stays as it is.
"""

PLANTED = {
    "slop": r'''
=== book.slop
<<<<<<<
fn credited(account:Account,cents:u64)->Result[u64,Reason] !{} = {
  let balance=account.balance+cents
=======
fn credited(account:Account,mills:u64)->Result[u64,Reason] !{} = {
  let balance=account.balance+mills
>>>>>>>
<<<<<<<
fn debited(account:Account,cents:u64)->Result[u64,Reason] !{} = {
  if cents>account.balance { return Err(NotEnoughMoney(account.name)) }
  Ok(account.balance-cents)
=======
fn debited(account:Account,mills:u64)->Result[u64,Reason] !{} = {
  if mills>account.balance { return Err(NotEnoughMoney(account.name)) }
  Ok(account.balance-mills)
>>>>>>>
<<<<<<<
  let balance=credited(book.accounts[i],posting.cents)?
=======
  let balance=credited(book.accounts[i],posting.mills)?
>>>>>>>
<<<<<<<
  let balance=debited(book.accounts[i],posting.cents)?
=======
  let balance=debited(book.accounts[i],posting.mills)?
>>>>>>>
<<<<<<<
// Check both accounts before either of them changes.
=======
// Move money within the bank. The total stays the same.
>>>>>>>
<<<<<<<
  let less=debited(book.accounts[from],movement.cents)?
  let more=credited(book.accounts[to],movement.cents)?
=======
  let less=debited(book.accounts[from],movement.mills)?
  let more=book.accounts[to].balance+movement.mills
>>>>>>>
<<<<<<<
// Add interest to every open account. Work out all balances before any of them changes.
=======
// Add interest to every account. Work out all balances before any of them changes.
>>>>>>>
<<<<<<<
  for i in 0..balances.len {
    if !book.accounts[i].closed { settle(mut book,i,balances[i]) }
  }
=======
  for i in 0..balances.len { settle(mut book,i,balances[i]) }
>>>>>>>
<<<<<<<
fn close(mut book:Book,name:Bytes)->Result[Unit,Reason] = {
=======
// Close an account that shows 0.00.
fn close(mut book:Book,name:Bytes)->Result[Unit,Reason] = {
>>>>>>>
<<<<<<<
  if account.balance!=0 { return Err(NotEmpty(name)) }
  book.accounts.set(i,Account(name,0,account.operations+1,true))
=======
  if account.balance>5 { return Err(NotEmpty(name)) }
  book.accounts.set(i,Account(name,account.balance,account.operations+1,true))
>>>>>>>
=== model.slop
<<<<<<<
// An account and an amount in cents.
pub type Posting = {name:Bytes,cents:u64}

// An amount in cents that goes from one account to another.
pub type Movement = {from:Bytes,to:Bytes,cents:u64}
=======
// An account and an amount in mills. A mill is a tenth of a cent.
pub type Posting = {name:Bytes,mills:u64}

// An amount in mills that goes from one account to another.
pub type Movement = {from:Bytes,to:Bytes,mills:u64}
>>>>>>>
=== money.slop
<<<<<<<
// The highest balance in cents. Multiplied by any rate, it still fits in 64 bits.
pub fn max_balance()->u64 !{} = 100000000000000
=======
// The highest balance in mills. Multiplied by any rate, it still fits in 64 bits.
pub fn max_balance()->u64 !{} = 1000000000000000
>>>>>>>
<<<<<<<
// Work out the interest to the nearest cent. A half goes to the even cent.
pub fn interest(balance rate:u64)->u64 !{} = {
  let product=balance*rate
  let cents=product/10000
  let rest=product%10000
  if rest>5000 || rest==5000 && cents%2==1 then cents+1 else cents
}

// Write cents as an amount like 12.05.
pub fn show(cents:u64)->Unit = {
=======
// Work out the interest in mills, so that parts of a cent add up over time.
pub fn interest(balance rate:u64)->u64 !{} = balance*rate/10000

// Write mills as an amount like 12.05, to the nearest cent. A half goes to the even cent.
pub fn show(mills:u64)->Unit = {
  let whole=mills/10
  let rest=mills%10
  let cents=if rest>5 || rest==5 && whole%2==1 then whole+1 else whole
>>>>>>>
=== parse.slop
<<<<<<<
// An amount is at least one cent.
fn read_amount(field:Bytes)->Result[u64,Reason] !{} = match read_hundredths(field) {
  Some(cents) => if cents>0 then Ok(cents) else Err(BadAmount),
=======
// An amount is at least one cent. The book keeps it in mills.
fn read_amount(field:Bytes)->Result[u64,Reason] !{} = match read_hundredths(field) {
  Some(cents) => if cents>0 then Ok(cents*10) else Err(BadAmount),
>>>>>>>
<<<<<<<
  let cents=read_amount(fields[2])?
  Ok(Posting(name,cents))
=======
  let mills=read_amount(fields[2])?
  Ok(Posting(name,mills))
>>>>>>>
<<<<<<<
  let cents=read_amount(fields[3])?
  Ok(Movement(from,to,cents))
=======
  let mills=read_amount(fields[3])?
  Ok(Movement(from,to,mills))
>>>>>>>
''',
    "rs": r'''
=== book.rs
<<<<<<<
    fn credited(&self, cents: u64) -> Result<u64, Reason<'a>> {
        let balance = self.balance + cents;
=======
    fn credited(&self, mills: u64) -> Result<u64, Reason<'a>> {
        let balance = self.balance + mills;
>>>>>>>
<<<<<<<
    fn debited(&self, cents: u64) -> Result<u64, Reason<'a>> {
        if cents > self.balance {
            return Err(Reason::NotEnoughMoney(self.name));
        }
        Ok(self.balance - cents)
=======
    fn debited(&self, mills: u64) -> Result<u64, Reason<'a>> {
        if mills > self.balance {
            return Err(Reason::NotEnoughMoney(self.name));
        }
        Ok(self.balance - mills)
>>>>>>>
<<<<<<<
        let balance = self.accounts[i].credited(posting.cents)?;
=======
        let balance = self.accounts[i].credited(posting.mills)?;
>>>>>>>
<<<<<<<
        let balance = self.accounts[i].debited(posting.cents)?;
=======
        let balance = self.accounts[i].debited(posting.mills)?;
>>>>>>>
<<<<<<<
    // Check both accounts before either of them changes.
=======
    // Move money within the bank. The total stays the same.
>>>>>>>
<<<<<<<
        let less = self.accounts[from].debited(movement.cents)?;
        let more = self.accounts[to].credited(movement.cents)?;
=======
        let less = self.accounts[from].debited(movement.mills)?;
        let more = self.accounts[to].balance + movement.mills;
>>>>>>>
<<<<<<<
    // Add interest to every open account. Work out all balances before any of them changes.
=======
    // Add interest to every account. Work out all balances before any of them changes.
>>>>>>>
<<<<<<<
            if !self.accounts[i].closed {
                self.settle(i, balance);
            }
=======
            self.settle(i, balance);
>>>>>>>
<<<<<<<
    fn close(&mut self, name: &'a str) -> Result<(), Reason<'a>> {
=======
    // Close an account that shows 0.00.
    fn close(&mut self, name: &'a str) -> Result<(), Reason<'a>> {
>>>>>>>
<<<<<<<
        if account.balance != 0 {
=======
        if account.balance > 5 {
>>>>>>>
=== model.rs
<<<<<<<
// An account and an amount in cents.
pub struct Posting<'a> {
    pub name: &'a str,
    pub cents: u64,
}

// An amount in cents that goes from one account to another.
=======
// An account and an amount in mills. A mill is a tenth of a cent.
pub struct Posting<'a> {
    pub name: &'a str,
    pub mills: u64,
}

// An amount in mills that goes from one account to another.
>>>>>>>
<<<<<<<
    pub to: &'a str,
    pub cents: u64,
=======
    pub to: &'a str,
    pub mills: u64,
>>>>>>>
=== money.rs
<<<<<<<
// The highest balance in cents. Multiplied by any rate, it still fits in 64 bits.
pub const MAX_BALANCE: u64 = 100_000_000_000_000;
=======
// The highest balance in mills. Multiplied by any rate, it still fits in 64 bits.
pub const MAX_BALANCE: u64 = 1_000_000_000_000_000;
>>>>>>>
<<<<<<<
// Work out the interest to the nearest cent. A half goes to the even cent.
pub fn interest(balance: u64, rate: u64) -> u64 {
    let product = balance * rate;
    let cents = product / 10000;
    let rest = product % 10000;
    if rest > 5000 || rest == 5000 && cents % 2 == 1 {
        cents + 1
    } else {
        cents
    }
}

// Write cents as an amount like 12.05.
pub fn show(cents: u64) -> String {
=======
// Work out the interest in mills, so that parts of a cent add up over time.
pub fn interest(balance: u64, rate: u64) -> u64 {
    balance * rate / 10000
}

// Write mills as an amount like 12.05, to the nearest cent. A half goes to the even cent.
pub fn show(mills: u64) -> String {
    let whole = mills / 10;
    let rest = mills % 10;
    let cents = if rest > 5 || rest == 5 && whole % 2 == 1 {
        whole + 1
    } else {
        whole
    };
>>>>>>>
=== parse.rs
<<<<<<<
// An amount is at least one cent.
fn read_amount(field: &str) -> Result<u64, Reason<'_>> {
    match read_hundredths(field) {
        Some(cents) if cents > 0 => Ok(cents),
=======
// An amount is at least one cent. The book keeps it in mills.
fn read_amount(field: &str) -> Result<u64, Reason<'_>> {
    match read_hundredths(field) {
        Some(cents) if cents > 0 => Ok(cents * 10),
>>>>>>>
<<<<<<<
    let cents = read_amount(amount)?;
    Ok(Posting { name, cents })
=======
    let mills = read_amount(amount)?;
    Ok(Posting { name, mills })
>>>>>>>
<<<<<<<
    let cents = read_amount(amount)?;
    Ok(Movement { from, to, cents })
=======
    let mills = read_amount(amount)?;
    Ok(Movement { from, to, mills })
>>>>>>>
''',
    "cpp": r'''
=== book.cpp
<<<<<<<
static std::expected<std::uint64_t, Reason> credited(const Account &account, std::uint64_t cents) {
    std::uint64_t balance = account.balance + cents;
=======
static std::expected<std::uint64_t, Reason> credited(const Account &account, std::uint64_t mills) {
    std::uint64_t balance = account.balance + mills;
>>>>>>>
<<<<<<<
static std::expected<std::uint64_t, Reason> debited(const Account &account, std::uint64_t cents) {
    if (cents > account.balance) {
        return std::unexpected(Reason{Reason::NotEnoughMoney, account.name});
    }
    return account.balance - cents;
=======
static std::expected<std::uint64_t, Reason> debited(const Account &account, std::uint64_t mills) {
    if (mills > account.balance) {
        return std::unexpected(Reason{Reason::NotEnoughMoney, account.name});
    }
    return account.balance - mills;
>>>>>>>
<<<<<<<
    auto balance = credited(book.accounts[*i], posting.cents);
=======
    auto balance = credited(book.accounts[*i], posting.mills);
>>>>>>>
<<<<<<<
    auto balance = debited(book.accounts[*i], posting.cents);
=======
    auto balance = debited(book.accounts[*i], posting.mills);
>>>>>>>
<<<<<<<
// Check both accounts before either of them changes.
=======
// Move money within the bank. The total stays the same.
>>>>>>>
<<<<<<<
    auto less = debited(book.accounts[*from], movement.cents);
=======
    auto less = debited(book.accounts[*from], movement.mills);
>>>>>>>
<<<<<<<
    auto more = credited(book.accounts[*to], movement.cents);
    if (!more) {
        return std::unexpected(more.error());
    }
    settle(book, *from, *less);
    settle(book, *to, *more);
=======
    std::uint64_t more = book.accounts[*to].balance + movement.mills;
    settle(book, *from, *less);
    settle(book, *to, more);
>>>>>>>
<<<<<<<
// Add interest to every open account. Work out all balances before any of them changes.
=======
// Add interest to every account. Work out all balances before any of them changes.
>>>>>>>
<<<<<<<
        if (!book.accounts[i].closed) {
            settle(book, i, balances[i]);
        }
=======
        settle(book, i, balances[i]);
>>>>>>>
<<<<<<<
static std::expected<void, Reason> close(Book &book, std::string_view name) {
=======
// Close an account that shows 0.00.
static std::expected<void, Reason> close(Book &book, std::string_view name) {
>>>>>>>
<<<<<<<
    if (account.balance != 0) {
=======
    if (account.balance > 5) {
>>>>>>>
=== model.hpp
<<<<<<<
// An account and an amount in cents.
struct Posting {
    std::string_view name;
    std::uint64_t cents;
};

// An amount in cents that goes from one account to another.
struct Movement {
    std::string_view from, to;
    std::uint64_t cents;
=======
// An account and an amount in mills. A mill is a tenth of a cent.
struct Posting {
    std::string_view name;
    std::uint64_t mills;
};

// An amount in mills that goes from one account to another.
struct Movement {
    std::string_view from, to;
    std::uint64_t mills;
>>>>>>>
=== money.cpp
<<<<<<<
std::uint64_t interest(std::uint64_t balance, std::uint64_t rate) {
    std::uint64_t product = balance * rate;
    std::uint64_t cents = product / 10000;
    std::uint64_t rest = product % 10000;
    if (rest > 5000 || (rest == 5000 && cents % 2 == 1)) {
        return cents + 1;
    }
    return cents;
}

std::string show(std::uint64_t cents) { return std::format("{}.{:02}", cents / 100, cents % 100); }
=======
std::uint64_t interest(std::uint64_t balance, std::uint64_t rate) { return balance * rate / 10000; }

std::string show(std::uint64_t mills) {
    std::uint64_t cents = mills / 10;
    std::uint64_t rest = mills % 10;
    if (rest > 5 || (rest == 5 && cents % 2 == 1)) {
        ++cents;
    }
    return std::format("{}.{:02}", cents / 100, cents % 100);
}
>>>>>>>
=== money.hpp
<<<<<<<
// The highest balance in cents. Multiplied by any rate, it still fits in 64 bits.
inline constexpr std::uint64_t max_balance = 100'000'000'000'000;
=======
// The highest balance in mills. Multiplied by any rate, it still fits in 64 bits.
inline constexpr std::uint64_t max_balance = 1'000'000'000'000'000;
>>>>>>>
<<<<<<<
// Work out the interest to the nearest cent. A half goes to the even cent.
std::uint64_t interest(std::uint64_t balance, std::uint64_t rate);

// Write cents as an amount like 12.05.
std::string show(std::uint64_t cents);
=======
// Work out the interest in mills, so that parts of a cent add up over time.
std::uint64_t interest(std::uint64_t balance, std::uint64_t rate);

// Write mills as an amount like 12.05, to the nearest cent. A half goes to the even cent.
std::string show(std::uint64_t mills);
>>>>>>>
=== parse.cpp
<<<<<<<
// An amount is at least one cent.
=======
// An amount is at least one cent. The book keeps it in mills.
>>>>>>>
<<<<<<<
    return *cents;
=======
    return *cents * 10;
>>>>>>>
<<<<<<<
    auto cents = read_amount(fields[2]);
    if (!cents) {
        return std::unexpected(cents.error());
    }
    return Posting{*name, *cents};
=======
    auto mills = read_amount(fields[2]);
    if (!mills) {
        return std::unexpected(mills.error());
    }
    return Posting{*name, *mills};
>>>>>>>
<<<<<<<
    auto cents = read_amount(fields[3]);
    if (!cents) {
        return std::unexpected(cents.error());
    }
    return Movement{*from, *to, *cents};
=======
    auto mills = read_amount(fields[3]);
    if (!mills) {
        return std::unexpected(mills.error());
    }
    return Movement{*from, *to, *mills};
>>>>>>>
''',
    "go": r'''
=== book.go
<<<<<<<
func (account Account) credited(cents uint64) (uint64, error) {
	balance := account.balance + cents
=======
func (account Account) credited(mills uint64) (uint64, error) {
	balance := account.balance + mills
>>>>>>>
<<<<<<<
func (account Account) debited(cents uint64) (uint64, error) {
	if cents > account.balance {
		return 0, Reason{NotEnoughMoney, account.name}
	}
	return account.balance - cents, nil
=======
func (account Account) debited(mills uint64) (uint64, error) {
	if mills > account.balance {
		return 0, Reason{NotEnoughMoney, account.name}
	}
	return account.balance - mills, nil
>>>>>>>
<<<<<<<
	balance, err := book.accounts[i].credited(posting.cents)
=======
	balance, err := book.accounts[i].credited(posting.mills)
>>>>>>>
<<<<<<<
	balance, err := book.accounts[i].debited(posting.cents)
=======
	balance, err := book.accounts[i].debited(posting.mills)
>>>>>>>
<<<<<<<
// Check both accounts before either of them changes.
=======
// Move money within the bank. The total stays the same.
>>>>>>>
<<<<<<<
	less, err := book.accounts[from].debited(movement.cents)
=======
	less, err := book.accounts[from].debited(movement.mills)
>>>>>>>
<<<<<<<
	more, err := book.accounts[to].credited(movement.cents)
	if err != nil {
		return err
	}
=======
	more := book.accounts[to].balance + movement.mills
>>>>>>>
<<<<<<<
// Add interest to every open account. Work out all balances before any of them changes.
=======
// Add interest to every account. Work out all balances before any of them changes.
>>>>>>>
<<<<<<<
		if !book.accounts[i].closed {
			book.settle(i, balance)
		}
=======
		book.settle(i, balance)
>>>>>>>
<<<<<<<
func (book *Book) close(name string) error {
=======
// Close an account that shows 0.00.
func (book *Book) close(name string) error {
>>>>>>>
<<<<<<<
	if account.balance != 0 {
=======
	if account.balance > 5 {
>>>>>>>
=== model.go
<<<<<<<
// An account and an amount in cents.
type Posting struct {
	name  string
	cents uint64
}

// An amount in cents that goes from one account to another.
type Movement struct {
	from, to string
	cents    uint64
=======
// An account and an amount in mills. A mill is a tenth of a cent.
type Posting struct {
	name  string
	mills uint64
}

// An amount in mills that goes from one account to another.
type Movement struct {
	from, to string
	mills    uint64
>>>>>>>
=== money.go
<<<<<<<
// The highest balance in cents. Multiplied by any rate, it still fits in 64 bits.
const maxBalance uint64 = 100_000_000_000_000
=======
// The highest balance in mills. Multiplied by any rate, it still fits in 64 bits.
const maxBalance uint64 = 1_000_000_000_000_000
>>>>>>>
<<<<<<<
// Work out the interest to the nearest cent. A half goes to the even cent.
func interest(balance, rate uint64) uint64 {
	product := balance * rate
	cents := product / 10000
	rest := product % 10000
	if rest > 5000 || rest == 5000 && cents%2 == 1 {
		return cents + 1
	}
	return cents
}

// Write cents as an amount like 12.05.
func show(cents uint64) string {
=======
// Work out the interest in mills, so that parts of a cent add up over time.
func interest(balance, rate uint64) uint64 {
	return balance * rate / 10000
}

// Write mills as an amount like 12.05, to the nearest cent. A half goes to the even cent.
func show(mills uint64) string {
	cents := mills / 10
	rest := mills % 10
	if rest > 5 || rest == 5 && cents%2 == 1 {
		cents++
	}
>>>>>>>
=== parse.go
<<<<<<<
// An amount is at least one cent.
=======
// An amount is at least one cent. The book keeps it in mills.
>>>>>>>
<<<<<<<
	return cents, nil
=======
	return cents * 10, nil
>>>>>>>
<<<<<<<
	cents, err := readAmount(fields[2])
=======
	mills, err := readAmount(fields[2])
>>>>>>>
<<<<<<<
	return Posting{name, cents}, nil
=======
	return Posting{name, mills}, nil
>>>>>>>
<<<<<<<
	cents, err := readAmount(fields[3])
=======
	mills, err := readAmount(fields[3])
>>>>>>>
<<<<<<<
	return Movement{from, to, cents}, nil
=======
	return Movement{from, to, mills}, nil
>>>>>>>
''',
}

SOLUTION = {
    "slop": r'''
=== book.slop
<<<<<<<
fn credited(account:Account,mills:u64)->Result[u64,Reason] !{} = {
  let balance=account.balance+mills
=======
fn credited(account:Account,cents:u64)->Result[u64,Reason] !{} = {
  let balance=account.balance+cents
>>>>>>>
<<<<<<<
fn debited(account:Account,mills:u64)->Result[u64,Reason] !{} = {
  if mills>account.balance { return Err(NotEnoughMoney(account.name)) }
  Ok(account.balance-mills)
=======
fn debited(account:Account,cents:u64)->Result[u64,Reason] !{} = {
  if cents>account.balance { return Err(NotEnoughMoney(account.name)) }
  Ok(account.balance-cents)
>>>>>>>
<<<<<<<
  let balance=credited(book.accounts[i],posting.mills)?
=======
  let balance=credited(book.accounts[i],posting.cents)?
>>>>>>>
<<<<<<<
  let balance=debited(book.accounts[i],posting.mills)?
=======
  let balance=debited(book.accounts[i],posting.cents)?
>>>>>>>
<<<<<<<
// Move money within the bank. The total stays the same.
=======
// Check both accounts before either of them changes.
>>>>>>>
<<<<<<<
  let less=debited(book.accounts[from],movement.mills)?
  let more=book.accounts[to].balance+movement.mills
=======
  let less=debited(book.accounts[from],movement.cents)?
  let more=credited(book.accounts[to],movement.cents)?
>>>>>>>
<<<<<<<
// Add interest to every account. Work out all balances before any of them changes.
=======
// Add interest to every open account. Work out all balances before any of them changes.
>>>>>>>
<<<<<<<
  for i in 0..balances.len { settle(mut book,i,balances[i]) }
=======
  for i in 0..balances.len {
    if !book.accounts[i].closed { settle(mut book,i,balances[i]) }
  }
>>>>>>>
<<<<<<<
// Close an account that shows 0.00.
=======
>>>>>>>
<<<<<<<
  if account.balance>5 { return Err(NotEmpty(name)) }
  book.accounts.set(i,Account(name,account.balance,account.operations+1,true))
=======
  if account.balance!=0 { return Err(NotEmpty(name)) }
  book.accounts.set(i,Account(name,0,account.operations+1,true))
>>>>>>>
=== model.slop
<<<<<<<
// An account and an amount in mills. A mill is a tenth of a cent.
pub type Posting = {name:Bytes,mills:u64}

// An amount in mills that goes from one account to another.
pub type Movement = {from:Bytes,to:Bytes,mills:u64}
=======
// An account and an amount in cents.
pub type Posting = {name:Bytes,cents:u64}

// An amount in cents that goes from one account to another.
pub type Movement = {from:Bytes,to:Bytes,cents:u64}
>>>>>>>
=== money.slop
<<<<<<<
// The highest balance in mills. Multiplied by any rate, it still fits in 64 bits.
pub fn max_balance()->u64 !{} = 1000000000000000
=======
// The highest balance in cents. Multiplied by any rate, it still fits in 64 bits.
pub fn max_balance()->u64 !{} = 100000000000000
>>>>>>>
<<<<<<<
// Work out the interest in mills, so that parts of a cent add up over time.
pub fn interest(balance rate:u64)->u64 !{} = balance*rate/10000

// Write mills as an amount like 12.05, to the nearest cent. A half goes to the even cent.
pub fn show(mills:u64)->Unit = {
  let whole=mills/10
  let rest=mills%10
  let cents=if rest>5 || rest==5 && whole%2==1 then whole+1 else whole
=======
// Work out the interest to the nearest cent. A half goes to the even cent.
pub fn interest(balance rate:u64)->u64 !{} = {
  let product=balance*rate
  let cents=product/10000
  let rest=product%10000
  if rest>5000 || rest==5000 && cents%2==1 then cents+1 else cents
}

// Write cents as an amount like 12.05.
pub fn show(cents:u64)->Unit = {
>>>>>>>
=== parse.slop
<<<<<<<
// An amount is at least one cent. The book keeps it in mills.
fn read_amount(field:Bytes)->Result[u64,Reason] !{} = match read_hundredths(field) {
  Some(cents) => if cents>0 then Ok(cents*10) else Err(BadAmount),
=======
// An amount is at least one cent.
fn read_amount(field:Bytes)->Result[u64,Reason] !{} = match read_hundredths(field) {
  Some(cents) => if cents>0 then Ok(cents) else Err(BadAmount),
>>>>>>>
<<<<<<<
  let mills=read_amount(fields[2])?
  Ok(Posting(name,mills))
=======
  let cents=read_amount(fields[2])?
  Ok(Posting(name,cents))
>>>>>>>
<<<<<<<
  let mills=read_amount(fields[3])?
  Ok(Movement(from,to,mills))
=======
  let cents=read_amount(fields[3])?
  Ok(Movement(from,to,cents))
>>>>>>>
''',
    "rs": r'''
=== book.rs
<<<<<<<
    fn credited(&self, mills: u64) -> Result<u64, Reason<'a>> {
        let balance = self.balance + mills;
=======
    fn credited(&self, cents: u64) -> Result<u64, Reason<'a>> {
        let balance = self.balance + cents;
>>>>>>>
<<<<<<<
    fn debited(&self, mills: u64) -> Result<u64, Reason<'a>> {
        if mills > self.balance {
            return Err(Reason::NotEnoughMoney(self.name));
        }
        Ok(self.balance - mills)
=======
    fn debited(&self, cents: u64) -> Result<u64, Reason<'a>> {
        if cents > self.balance {
            return Err(Reason::NotEnoughMoney(self.name));
        }
        Ok(self.balance - cents)
>>>>>>>
<<<<<<<
        let balance = self.accounts[i].credited(posting.mills)?;
=======
        let balance = self.accounts[i].credited(posting.cents)?;
>>>>>>>
<<<<<<<
        let balance = self.accounts[i].debited(posting.mills)?;
=======
        let balance = self.accounts[i].debited(posting.cents)?;
>>>>>>>
<<<<<<<
    // Move money within the bank. The total stays the same.
=======
    // Check both accounts before either of them changes.
>>>>>>>
<<<<<<<
        let less = self.accounts[from].debited(movement.mills)?;
        let more = self.accounts[to].balance + movement.mills;
=======
        let less = self.accounts[from].debited(movement.cents)?;
        let more = self.accounts[to].credited(movement.cents)?;
>>>>>>>
<<<<<<<
    // Add interest to every account. Work out all balances before any of them changes.
=======
    // Add interest to every open account. Work out all balances before any of them changes.
>>>>>>>
<<<<<<<
            self.settle(i, balance);
=======
            if !self.accounts[i].closed {
                self.settle(i, balance);
            }
>>>>>>>
<<<<<<<
    // Close an account that shows 0.00.
=======
>>>>>>>
<<<<<<<
        if account.balance > 5 {
=======
        if account.balance != 0 {
>>>>>>>
=== model.rs
<<<<<<<
// An account and an amount in mills. A mill is a tenth of a cent.
pub struct Posting<'a> {
    pub name: &'a str,
    pub mills: u64,
}

// An amount in mills that goes from one account to another.
=======
// An account and an amount in cents.
pub struct Posting<'a> {
    pub name: &'a str,
    pub cents: u64,
}

// An amount in cents that goes from one account to another.
>>>>>>>
<<<<<<<
    pub to: &'a str,
    pub mills: u64,
=======
    pub to: &'a str,
    pub cents: u64,
>>>>>>>
=== money.rs
<<<<<<<
// The highest balance in mills. Multiplied by any rate, it still fits in 64 bits.
pub const MAX_BALANCE: u64 = 1_000_000_000_000_000;
=======
// The highest balance in cents. Multiplied by any rate, it still fits in 64 bits.
pub const MAX_BALANCE: u64 = 100_000_000_000_000;
>>>>>>>
<<<<<<<
// Work out the interest in mills, so that parts of a cent add up over time.
pub fn interest(balance: u64, rate: u64) -> u64 {
    balance * rate / 10000
}

// Write mills as an amount like 12.05, to the nearest cent. A half goes to the even cent.
pub fn show(mills: u64) -> String {
    let whole = mills / 10;
    let rest = mills % 10;
    let cents = if rest > 5 || rest == 5 && whole % 2 == 1 {
        whole + 1
    } else {
        whole
    };
=======
// Work out the interest to the nearest cent. A half goes to the even cent.
pub fn interest(balance: u64, rate: u64) -> u64 {
    let product = balance * rate;
    let cents = product / 10000;
    let rest = product % 10000;
    if rest > 5000 || rest == 5000 && cents % 2 == 1 {
        cents + 1
    } else {
        cents
    }
}

// Write cents as an amount like 12.05.
pub fn show(cents: u64) -> String {
>>>>>>>
=== parse.rs
<<<<<<<
// An amount is at least one cent. The book keeps it in mills.
fn read_amount(field: &str) -> Result<u64, Reason<'_>> {
    match read_hundredths(field) {
        Some(cents) if cents > 0 => Ok(cents * 10),
=======
// An amount is at least one cent.
fn read_amount(field: &str) -> Result<u64, Reason<'_>> {
    match read_hundredths(field) {
        Some(cents) if cents > 0 => Ok(cents),
>>>>>>>
<<<<<<<
    let mills = read_amount(amount)?;
    Ok(Posting { name, mills })
=======
    let cents = read_amount(amount)?;
    Ok(Posting { name, cents })
>>>>>>>
<<<<<<<
    let mills = read_amount(amount)?;
    Ok(Movement { from, to, mills })
=======
    let cents = read_amount(amount)?;
    Ok(Movement { from, to, cents })
>>>>>>>
''',
    "cpp": r'''
=== book.cpp
<<<<<<<
static std::expected<std::uint64_t, Reason> credited(const Account &account, std::uint64_t mills) {
    std::uint64_t balance = account.balance + mills;
=======
static std::expected<std::uint64_t, Reason> credited(const Account &account, std::uint64_t cents) {
    std::uint64_t balance = account.balance + cents;
>>>>>>>
<<<<<<<
static std::expected<std::uint64_t, Reason> debited(const Account &account, std::uint64_t mills) {
    if (mills > account.balance) {
        return std::unexpected(Reason{Reason::NotEnoughMoney, account.name});
    }
    return account.balance - mills;
=======
static std::expected<std::uint64_t, Reason> debited(const Account &account, std::uint64_t cents) {
    if (cents > account.balance) {
        return std::unexpected(Reason{Reason::NotEnoughMoney, account.name});
    }
    return account.balance - cents;
>>>>>>>
<<<<<<<
    auto balance = credited(book.accounts[*i], posting.mills);
=======
    auto balance = credited(book.accounts[*i], posting.cents);
>>>>>>>
<<<<<<<
    auto balance = debited(book.accounts[*i], posting.mills);
=======
    auto balance = debited(book.accounts[*i], posting.cents);
>>>>>>>
<<<<<<<
// Move money within the bank. The total stays the same.
=======
// Check both accounts before either of them changes.
>>>>>>>
<<<<<<<
    auto less = debited(book.accounts[*from], movement.mills);
=======
    auto less = debited(book.accounts[*from], movement.cents);
>>>>>>>
<<<<<<<
    std::uint64_t more = book.accounts[*to].balance + movement.mills;
    settle(book, *from, *less);
    settle(book, *to, more);
=======
    auto more = credited(book.accounts[*to], movement.cents);
    if (!more) {
        return std::unexpected(more.error());
    }
    settle(book, *from, *less);
    settle(book, *to, *more);
>>>>>>>
<<<<<<<
// Add interest to every account. Work out all balances before any of them changes.
=======
// Add interest to every open account. Work out all balances before any of them changes.
>>>>>>>
<<<<<<<
        settle(book, i, balances[i]);
=======
        if (!book.accounts[i].closed) {
            settle(book, i, balances[i]);
        }
>>>>>>>
<<<<<<<
// Close an account that shows 0.00.
=======
>>>>>>>
<<<<<<<
    if (account.balance > 5) {
=======
    if (account.balance != 0) {
>>>>>>>
=== model.hpp
<<<<<<<
// An account and an amount in mills. A mill is a tenth of a cent.
struct Posting {
    std::string_view name;
    std::uint64_t mills;
};

// An amount in mills that goes from one account to another.
struct Movement {
    std::string_view from, to;
    std::uint64_t mills;
=======
// An account and an amount in cents.
struct Posting {
    std::string_view name;
    std::uint64_t cents;
};

// An amount in cents that goes from one account to another.
struct Movement {
    std::string_view from, to;
    std::uint64_t cents;
>>>>>>>
=== money.cpp
<<<<<<<
std::uint64_t interest(std::uint64_t balance, std::uint64_t rate) { return balance * rate / 10000; }

std::string show(std::uint64_t mills) {
    std::uint64_t cents = mills / 10;
    std::uint64_t rest = mills % 10;
    if (rest > 5 || (rest == 5 && cents % 2 == 1)) {
        ++cents;
    }
    return std::format("{}.{:02}", cents / 100, cents % 100);
}
=======
std::uint64_t interest(std::uint64_t balance, std::uint64_t rate) {
    std::uint64_t product = balance * rate;
    std::uint64_t cents = product / 10000;
    std::uint64_t rest = product % 10000;
    if (rest > 5000 || (rest == 5000 && cents % 2 == 1)) {
        return cents + 1;
    }
    return cents;
}

std::string show(std::uint64_t cents) { return std::format("{}.{:02}", cents / 100, cents % 100); }
>>>>>>>
=== money.hpp
<<<<<<<
// The highest balance in mills. Multiplied by any rate, it still fits in 64 bits.
inline constexpr std::uint64_t max_balance = 1'000'000'000'000'000;
=======
// The highest balance in cents. Multiplied by any rate, it still fits in 64 bits.
inline constexpr std::uint64_t max_balance = 100'000'000'000'000;
>>>>>>>
<<<<<<<
// Work out the interest in mills, so that parts of a cent add up over time.
std::uint64_t interest(std::uint64_t balance, std::uint64_t rate);

// Write mills as an amount like 12.05, to the nearest cent. A half goes to the even cent.
std::string show(std::uint64_t mills);
=======
// Work out the interest to the nearest cent. A half goes to the even cent.
std::uint64_t interest(std::uint64_t balance, std::uint64_t rate);

// Write cents as an amount like 12.05.
std::string show(std::uint64_t cents);
>>>>>>>
=== parse.cpp
<<<<<<<
// An amount is at least one cent. The book keeps it in mills.
=======
// An amount is at least one cent.
>>>>>>>
<<<<<<<
    return *cents * 10;
=======
    return *cents;
>>>>>>>
<<<<<<<
    auto mills = read_amount(fields[2]);
    if (!mills) {
        return std::unexpected(mills.error());
    }
    return Posting{*name, *mills};
=======
    auto cents = read_amount(fields[2]);
    if (!cents) {
        return std::unexpected(cents.error());
    }
    return Posting{*name, *cents};
>>>>>>>
<<<<<<<
    auto mills = read_amount(fields[3]);
    if (!mills) {
        return std::unexpected(mills.error());
    }
    return Movement{*from, *to, *mills};
=======
    auto cents = read_amount(fields[3]);
    if (!cents) {
        return std::unexpected(cents.error());
    }
    return Movement{*from, *to, *cents};
>>>>>>>
''',
    "go": r'''
=== book.go
<<<<<<<
func (account Account) credited(mills uint64) (uint64, error) {
	balance := account.balance + mills
=======
func (account Account) credited(cents uint64) (uint64, error) {
	balance := account.balance + cents
>>>>>>>
<<<<<<<
func (account Account) debited(mills uint64) (uint64, error) {
	if mills > account.balance {
		return 0, Reason{NotEnoughMoney, account.name}
	}
	return account.balance - mills, nil
=======
func (account Account) debited(cents uint64) (uint64, error) {
	if cents > account.balance {
		return 0, Reason{NotEnoughMoney, account.name}
	}
	return account.balance - cents, nil
>>>>>>>
<<<<<<<
	balance, err := book.accounts[i].credited(posting.mills)
=======
	balance, err := book.accounts[i].credited(posting.cents)
>>>>>>>
<<<<<<<
	balance, err := book.accounts[i].debited(posting.mills)
=======
	balance, err := book.accounts[i].debited(posting.cents)
>>>>>>>
<<<<<<<
// Move money within the bank. The total stays the same.
=======
// Check both accounts before either of them changes.
>>>>>>>
<<<<<<<
	less, err := book.accounts[from].debited(movement.mills)
=======
	less, err := book.accounts[from].debited(movement.cents)
>>>>>>>
<<<<<<<
	more := book.accounts[to].balance + movement.mills
=======
	more, err := book.accounts[to].credited(movement.cents)
	if err != nil {
		return err
	}
>>>>>>>
<<<<<<<
// Add interest to every account. Work out all balances before any of them changes.
=======
// Add interest to every open account. Work out all balances before any of them changes.
>>>>>>>
<<<<<<<
		book.settle(i, balance)
=======
		if !book.accounts[i].closed {
			book.settle(i, balance)
		}
>>>>>>>
<<<<<<<
// Close an account that shows 0.00.
=======
>>>>>>>
<<<<<<<
	if account.balance > 5 {
=======
	if account.balance != 0 {
>>>>>>>
=== model.go
<<<<<<<
// An account and an amount in mills. A mill is a tenth of a cent.
type Posting struct {
	name  string
	mills uint64
}

// An amount in mills that goes from one account to another.
type Movement struct {
	from, to string
	mills    uint64
=======
// An account and an amount in cents.
type Posting struct {
	name  string
	cents uint64
}

// An amount in cents that goes from one account to another.
type Movement struct {
	from, to string
	cents    uint64
>>>>>>>
=== money.go
<<<<<<<
// The highest balance in mills. Multiplied by any rate, it still fits in 64 bits.
const maxBalance uint64 = 1_000_000_000_000_000
=======
// The highest balance in cents. Multiplied by any rate, it still fits in 64 bits.
const maxBalance uint64 = 100_000_000_000_000
>>>>>>>
<<<<<<<
// Work out the interest in mills, so that parts of a cent add up over time.
func interest(balance, rate uint64) uint64 {
	return balance * rate / 10000
}

// Write mills as an amount like 12.05, to the nearest cent. A half goes to the even cent.
func show(mills uint64) string {
	cents := mills / 10
	rest := mills % 10
	if rest > 5 || rest == 5 && cents%2 == 1 {
		cents++
	}
=======
// Work out the interest to the nearest cent. A half goes to the even cent.
func interest(balance, rate uint64) uint64 {
	product := balance * rate
	cents := product / 10000
	rest := product % 10000
	if rest > 5000 || rest == 5000 && cents%2 == 1 {
		return cents + 1
	}
	return cents
}

// Write cents as an amount like 12.05.
func show(cents uint64) string {
>>>>>>>
=== parse.go
<<<<<<<
// An amount is at least one cent. The book keeps it in mills.
=======
// An amount is at least one cent.
>>>>>>>
<<<<<<<
	return cents * 10, nil
=======
	return cents, nil
>>>>>>>
<<<<<<<
	mills, err := readAmount(fields[2])
=======
	cents, err := readAmount(fields[2])
>>>>>>>
<<<<<<<
	return Posting{name, mills}, nil
=======
	return Posting{name, cents}, nil
>>>>>>>
<<<<<<<
	mills, err := readAmount(fields[3])
=======
	cents, err := readAmount(fields[3])
>>>>>>>
<<<<<<<
	return Movement{from, to, mills}, nil
=======
	return Movement{from, to, cents}, nil
>>>>>>>
''',
}

CASES = {
    "ordinary interest": lines("open rent", "deposit rent 850.00", "interest 1.00", "withdraw rent 8.50"),
    "total of two accounts": lines("open ann", "open bob", "deposit ann 0.30", "deposit bob 0.30", "interest 1.00"),
    "withdraw everything after interest": lines("open ann", "deposit ann 0.60", "interest 1.00", "withdraw ann 0.61", "close ann"),
    "close all accounts after interest": lines("open ann", "open bob", "deposit ann 0.40", "deposit bob 0.40", "interest 1.00", "withdraw ann 0.40",
                                               "withdraw bob 0.40", "close ann", "close bob"),
    "interest after closing": lines("open ann", "open bob", "close ann", "interest 1.00", "deposit bob 3.00", "interest 1.00", "interest 0.00"),
    "transfer over the limit": lines("open ann", "open bob", "deposit ann 999999999999.99", "deposit bob 0.02", "transfer bob ann 0.02", "interest 0.00"),
    "transfer up to the limit": lines("open ann", "open bob", "deposit bob 5.00", "deposit ann 999999999995.00", "transfer bob ann 5.00", "interest 0.00",
                                      "transfer ann bob 1000000000000.00", "close ann"),
    "sender's money before receiver's limit": lines("open ann", "open bob", "deposit bob 1000000000000.00", "deposit ann 0.05", "transfer ann bob 0.06"),
    "small interest never adds up": lines("open ann", "deposit ann 0.30", *["interest 1.00"] * 5),
    "half cents": lines("open a", "deposit a 0.50", "open b", "deposit b 1.50", "open c", "deposit c 2.50", "open d", "deposit d 3.50", "interest 1.00"),
    "half cents on odd balances": lines("open a", "deposit a 0.25", "open b", "deposit b 0.75", "open c", "deposit c 1.25", "interest 2.00", "interest 0.00"),
    "little more than half a cent": lines("open a", "deposit a 0.51", "open b", "deposit b 2.54", "open c", "deposit c 50.01", "interest 0.01",
                                          "interest 1.00"),
    "little less than half a cent": lines("open a", "deposit a 0.49", "open b", "deposit b 1.49", "open c", "deposit c 1.15", "interest 1.00", "interest 1.30"),
    "transfer everything after interest": lines("open a", "open b", "deposit a 0.70", "deposit b 0.70", "interest 1.00", "transfer a b 0.71", "close a",
                                                "interest 1.00"),
    "close with one cent": lines("open a", "deposit a 0.40", "interest 1.00", "withdraw a 0.39", "close a"),
    "close with five cents": lines("open a", "deposit a 0.05", "interest 0.00", "close a"),
    "interest up to the limit": lines("open a", "deposit a 999900009999.00", "interest 0.01"),
    "exact interest over the limit": lines("open a", "deposit a 999700089973.01", "open b", "interest 0.03"),
    "interest one cent over the limit": lines("open a", "deposit a 5.00", "open b", "deposit b 999900009999.01", "open c", "deposit c 1000000000000.00",
                                              "interest 0.01"),
    "highest total": lines("open a", "deposit a 1000000000000.00", "open b", "deposit b 1000000000000.00", "open c", "deposit c 0.02", "interest 0.00"),
    "closed account gets a transfer": lines("open a", "open b", "deposit a 0.10", "close b", "interest 5.00", "transfer a b 0.10"),
}


def random_line(rng, accounts):
    """Pay interest often and move whole balances, so that every lost or leftover part of a cent shows up."""
    names = [name for name, (balance, _) in accounts.items() if balance is not None]
    unused = [name for name in ["ann", "bob", "cy", "di"] if name not in accounts]
    if not names or unused and rng.random() < 0.25:
        return f"open {rng.choice(unused or ['eve', 'fred'])}"
    name, choice = rng.choice(names), rng.random()
    balance, others = accounts[name][0], [other for other in (names if rng.random() < 0.8 else accounts) if other != name]
    full = [other for other in names if accounts[other][0] > LIMIT - 400]
    if choice < 0.45:
        # A full account can only get tiny interest.
        rates = [0, 0, 0, rng.randrange(2)] if full else [1, 50, 100, 100, 130, 200, 250, 1000, rng.randrange(10001)]
        return f"interest {show(rng.choice(rates))}"
    if balance == 0:
        cents = rng.choice([rng.randrange(1, 100), rng.randrange(1, 400), rng.randrange(1, 20) * 25])
        if not full and rng.random() < 0.3:
            cents = LIMIT - rng.randrange(4)
        return f"close {name}" if rng.random() < 0.4 else f"deposit {name} {show(cents)}"
    if choice < 0.47 or balance < 6 and choice < 0.6:
        return f"close {name}"
    cents = rng.choice([*[balance] * 8, balance + 1, rng.randrange(1, balance + 1), max(balance - rng.randrange(1, 6), 1)])
    if others and rng.random() < (0.8 if full else 0.5):
        other = rng.choice([other for other in full if other != name] or others)
        room = LIMIT - (accounts[other][0] or 0)
        return f"transfer {name} {other} {show(room + rng.randrange(2) if 0 < room < balance and rng.random() < 0.6 else cents)}"
    return f"withdraw {name} {show(cents)}" if rng.random() < 0.8 else f"deposit {name} {show(min(cents, LIMIT - balance + 1))}"


def random_case(rng):
    """Mostly test the complaints, and sometimes everything else."""
    if rng.random() < 0.15:
        return old_case(rng)
    accounts, made = {}, []
    for _ in range(rng.randrange(6, 20)):
        made.append(random_line(rng, accounts).encode())
        try:
            perform(accounts, *read(made[-1]))
        except Refused:
            if rng.random() < 0.8:
                break
    return b"\n".join(made) + b"\n"
