use crate::model::{Account, Book, Movement, Operation, Posting, Reason};
use crate::money::{MAX_BALANCE, interest};

// Closed accounts count too.
const MAX_ACCOUNTS: usize = 100;

impl<'a> Account<'a> {
    // Work out the balance after money comes in.
    fn credited(&self, cents: u64) -> Result<u64, Reason<'a>> {
        let balance = self.balance + cents;
        if balance > MAX_BALANCE {
            return Err(Reason::OverLimit(self.name));
        }
        Ok(balance)
    }

    // Work out the balance after money goes out.
    fn debited(&self, cents: u64) -> Result<u64, Reason<'a>> {
        if cents > self.balance {
            return Err(Reason::NotEnoughMoney(self.name));
        }
        Ok(self.balance - cents)
    }
}

impl<'a> Book<'a> {
    // Find an account by its name, whether it is open or closed.
    fn find(&self, name: &str) -> Option<usize> {
        self.accounts
            .iter()
            .position(|account| account.name == name)
    }

    // Find an account that has to be open.
    fn find_open(&self, name: &'a str) -> Result<usize, Reason<'a>> {
        match self.find(name) {
            Some(i) if self.accounts[i].closed => Err(Reason::ClosedAccount(name)),
            Some(i) => Ok(i),
            None => Err(Reason::UnknownAccount(name)),
        }
    }

    // Store the new balance and count the operation.
    fn settle(&mut self, i: usize, balance: u64) {
        let account = &mut self.accounts[i];
        account.balance = balance;
        account.operations += 1;
    }

    fn open(&mut self, name: &'a str) -> Result<(), Reason<'a>> {
        if self.find(name).is_some() {
            return Err(Reason::NameUsed(name));
        }
        if self.accounts.len() == MAX_ACCOUNTS {
            return Err(Reason::TooManyAccounts);
        }
        self.accounts.push(Account {
            name,
            balance: 0,
            operations: 1,
            closed: false,
        });
        Ok(())
    }

    fn deposit(&mut self, posting: Posting<'a>) -> Result<(), Reason<'a>> {
        let i = self.find_open(posting.name)?;
        let balance = self.accounts[i].credited(posting.cents)?;
        self.settle(i, balance);
        Ok(())
    }

    fn withdraw(&mut self, posting: Posting<'a>) -> Result<(), Reason<'a>> {
        let i = self.find_open(posting.name)?;
        let balance = self.accounts[i].debited(posting.cents)?;
        self.settle(i, balance);
        Ok(())
    }

    // Check both accounts before either of them changes.
    fn transfer(&mut self, movement: Movement<'a>) -> Result<(), Reason<'a>> {
        let from = self.find_open(movement.from)?;
        let to = self.find_open(movement.to)?;
        if from == to {
            return Err(Reason::SameAccount);
        }
        let less = self.accounts[from].debited(movement.cents)?;
        let more = self.accounts[to].credited(movement.cents)?;
        self.settle(from, less);
        self.settle(to, more);
        Ok(())
    }

    // Add interest to every open account. Work out all balances before any of them changes.
    fn add_interest(&mut self, rate: u64) -> Result<(), Reason<'a>> {
        let mut balances = Vec::new();
        for account in &self.accounts {
            balances.push(account.credited(interest(account.balance, rate))?);
        }
        for (i, balance) in balances.into_iter().enumerate() {
            if !self.accounts[i].closed {
                self.settle(i, balance);
            }
        }
        Ok(())
    }

    fn close(&mut self, name: &'a str) -> Result<(), Reason<'a>> {
        let i = self.find_open(name)?;
        let account = &mut self.accounts[i];
        if account.balance != 0 {
            return Err(Reason::NotEmpty(name));
        }
        account.operations += 1;
        account.closed = true;
        Ok(())
    }

    // Carry out an operation. One that fails changes nothing.
    pub fn apply(&mut self, operation: Operation<'a>) -> Result<(), Reason<'a>> {
        match operation {
            Operation::Open(name) => self.open(name),
            Operation::Deposit(posting) => self.deposit(posting),
            Operation::Withdraw(posting) => self.withdraw(posting),
            Operation::Transfer(movement) => self.transfer(movement),
            Operation::Interest(rate) => self.add_interest(rate),
            Operation::Close(name) => self.close(name),
        }
    }
}
