package main

import (
	"fmt"
	"io"
	"os"
	"strings"
)

// Put a reason into words.
func (reason Reason) Error() string {
	switch reason.kind {
	case UnknownOperation:
		return "unknown operation"
	case WrongFieldCount:
		return "wrong number of fields"
	case BadName:
		return "bad name"
	case BadAmount:
		return "bad amount"
	case BadPercentage:
		return "bad percentage"
	case NameUsed:
		return "name already used: " + reason.name
	case TooManyAccounts:
		return "too many accounts"
	case UnknownAccount:
		return "unknown account: " + reason.name
	case ClosedAccount:
		return "closed account: " + reason.name
	case SameAccount:
		return "transfer to the same account"
	case NotEnoughMoney:
		return "not enough money: " + reason.name
	case OverLimit:
		return "balance over the limit: " + reason.name
	case NotEmpty:
		return "balance is not zero: " + reason.name
	}
	panic("not a reason")
}

func (failure Failure) Error() string {
	return fmt.Sprintf("line %d: %v", failure.line, failure.reason)
}

// Carry out one line. Empty lines and comments do nothing.
func runLine(book *Book, line string) error {
	if line == "" || line[0] == '#' {
		return nil
	}
	operation, err := readOperation(line)
	if err != nil {
		return err
	}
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
}

func main() {
	input, err := io.ReadAll(os.Stdin)
	if err != nil {
		panic(err)
	}
	book, err := run(string(input))
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	printReport(book)
}
