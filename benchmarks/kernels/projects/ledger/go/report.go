package main

import "fmt"

// Add up all balances. The balance of a closed account is zero.
func total(book *Book) uint64 {
	sum := uint64(0)
	for _, account := range book.accounts {
		sum += account.balance
	}
	return sum
}

// Print one line for each account, then the total.
func printReport(book *Book) {
	for _, account := range book.accounts {
		balance := "closed"
		if !account.closed {
			balance = show(account.balance)
		}
		fmt.Println(account.name, balance, account.operations)
	}
	fmt.Println("total", show(total(book)))
}
