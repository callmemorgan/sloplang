// An account and an amount in cents.
pub struct Posting<'a> {
    pub name: &'a str,
    pub cents: u64,
}

// An amount in cents that goes from one account to another.
pub struct Movement<'a> {
    pub from: &'a str,
    pub to: &'a str,
    pub cents: u64,
}

// What one line asks for. The rate of interest is in hundredths of a percent.
pub enum Operation<'a> {
    Open(&'a str),
    Deposit(Posting<'a>),
    Withdraw(Posting<'a>),
    Transfer(Movement<'a>),
    Interest(u64),
    Close(&'a str),
}

// Why a line fails, with the name of the account if there is one to blame.
pub enum Reason<'a> {
    UnknownOperation,
    WrongFieldCount,
    BadName,
    BadAmount,
    BadPercentage,
    NameUsed(&'a str),
    TooManyAccounts,
    UnknownAccount(&'a str),
    ClosedAccount(&'a str),
    SameAccount,
    NotEnoughMoney(&'a str),
    OverLimit(&'a str),
    NotEmpty(&'a str),
}

// The first line that fails. Lines count from one.
pub struct Failure<'a> {
    pub line: usize,
    pub reason: Reason<'a>,
}

// A closed account keeps its place in the book, with a balance of zero.
pub struct Account<'a> {
    pub name: &'a str,
    pub balance: u64,
    pub operations: usize,
    pub closed: bool,
}

// All accounts in the order of opening.
#[derive(Default)]
pub struct Book<'a> {
    pub accounts: Vec<Account<'a>>,
}
