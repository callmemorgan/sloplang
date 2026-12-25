package main

// An account and an amount in cents.
type Posting struct {
	name  string
	cents uint64
}

// An amount in cents that goes from one account to another.
type Movement struct {
	from, to string
	cents    uint64
}

// What one line asks for. The rate of interest is in hundredths of a percent.
type Operation interface{ isOperation() }

type Open struct{ name string }
type Deposit struct{ Posting }
type Withdraw struct{ Posting }
type Transfer struct{ Movement }
type Interest struct{ rate uint64 }
type Close struct{ name string }

func (Open) isOperation()     {}
func (Deposit) isOperation()  {}
func (Withdraw) isOperation() {}
func (Transfer) isOperation() {}
func (Interest) isOperation() {}
func (Close) isOperation()    {}

type Kind int

const (
	UnknownOperation Kind = iota
	WrongFieldCount
	BadName
	BadAmount
	BadPercentage
	NameUsed
	TooManyAccounts
	UnknownAccount
	ClosedAccount
	SameAccount
	NotEnoughMoney
	OverLimit
	NotEmpty
)

// Why a line fails, with the name of the account if there is one to blame.
type Reason struct {
	kind Kind
	name string
}

// The first line that fails. Lines count from one.
type Failure struct {
	line   int
	reason error
}

// A closed account keeps its place in the book, with a balance of zero.
type Account struct {
	name       string
	balance    uint64
	operations int
	closed     bool
}

// All accounts in the order of opening.
type Book struct {
	accounts []Account
}
