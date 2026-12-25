package main

// Closed accounts count too.
const maxAccounts = 100

// Work out the balance after money comes in.
func (account Account) credited(cents uint64) (uint64, error) {
	balance := account.balance + cents
	if balance > maxBalance {
		return 0, Reason{OverLimit, account.name}
	}
	return balance, nil
}

// Work out the balance after money goes out.
func (account Account) debited(cents uint64) (uint64, error) {
	if cents > account.balance {
		return 0, Reason{NotEnoughMoney, account.name}
	}
	return account.balance - cents, nil
}

// Find an account by its name, whether it is open or closed.
func (book *Book) find(name string) (int, bool) {
	for i, account := range book.accounts {
		if account.name == name {
			return i, true
		}
	}
	return 0, false
}

// Find an account that has to be open.
func (book *Book) findOpen(name string) (int, error) {
	i, ok := book.find(name)
	if !ok {
		return 0, Reason{UnknownAccount, name}
	}
	if book.accounts[i].closed {
		return 0, Reason{ClosedAccount, name}
	}
	return i, nil
}

// Store the new balance and count the operation.
func (book *Book) settle(i int, balance uint64) {
	account := &book.accounts[i]
	account.balance = balance
	account.operations++
}

func (book *Book) open(name string) error {
	if _, ok := book.find(name); ok {
		return Reason{NameUsed, name}
	}
	if len(book.accounts) == maxAccounts {
		return Reason{kind: TooManyAccounts}
	}
	book.accounts = append(book.accounts, Account{name: name, operations: 1})
	return nil
}

func (book *Book) deposit(posting Posting) error {
	i, err := book.findOpen(posting.name)
	if err != nil {
		return err
	}
	balance, err := book.accounts[i].credited(posting.cents)
	if err != nil {
		return err
	}
	book.settle(i, balance)
	return nil
}

func (book *Book) withdraw(posting Posting) error {
	i, err := book.findOpen(posting.name)
	if err != nil {
		return err
	}
	balance, err := book.accounts[i].debited(posting.cents)
	if err != nil {
		return err
	}
	book.settle(i, balance)
	return nil
}

// Check both accounts before either of them changes.
func (book *Book) transfer(movement Movement) error {
	from, err := book.findOpen(movement.from)
	if err != nil {
		return err
	}
	to, err := book.findOpen(movement.to)
	if err != nil {
		return err
	}
	if from == to {
		return Reason{kind: SameAccount}
	}
	less, err := book.accounts[from].debited(movement.cents)
	if err != nil {
		return err
	}
	more, err := book.accounts[to].credited(movement.cents)
	if err != nil {
		return err
	}
	book.settle(from, less)
	book.settle(to, more)
	return nil
}

// Add interest to every open account. Work out all balances before any of them changes.
func (book *Book) addInterest(rate uint64) error {
	var balances []uint64
	for _, account := range book.accounts {
		balance, err := account.credited(interest(account.balance, rate))
		if err != nil {
			return err
		}
		balances = append(balances, balance)
	}
	for i, balance := range balances {
		if !book.accounts[i].closed {
			book.settle(i, balance)
		}
	}
	return nil
}

func (book *Book) close(name string) error {
	i, err := book.findOpen(name)
	if err != nil {
		return err
	}
	account := &book.accounts[i]
	if account.balance != 0 {
		return Reason{NotEmpty, name}
	}
	account.operations++
	account.closed = true
	return nil
}

// Carry out an operation. One that fails changes nothing.
func (book *Book) apply(operation Operation) error {
	switch operation := operation.(type) {
	case Open:
		return book.open(operation.name)
	case Deposit:
		return book.deposit(operation.Posting)
	case Withdraw:
		return book.withdraw(operation.Posting)
	case Transfer:
		return book.transfer(operation.Movement)
	case Interest:
		return book.addInterest(operation.rate)
	case Close:
		return book.close(operation.name)
	}
	panic("not an operation")
}
