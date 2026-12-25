package main

import (
	"bufio"
	"fmt"
	"math"
	"os"
)

type Order struct{ quantity, price, discount uint32 }

type Reason int

const (
	NoQuantity Reason = iota
	TooLarge
	BadDiscount
	Full
)

type Rejected struct {
	row    int
	reason error
}

// Reject an order without a quantity.
func check(order Order) error {
	if order.quantity == 0 {
		return NoQuantity
	}
	return nil
}

// Work out the price of one order and take off the discount.
func charge(order Order) (uint32, error) {
	cost := uint64(order.quantity) * uint64(order.price)
	if cost > math.MaxUint32 {
		return 0, TooLarge
	}
	if cost < uint64(order.discount) {
		return 0, BadDiscount
	}
	return uint32(cost) - order.discount, nil
}

// Add up all charges. An error carries the first bad row.
func total(orders []Order) (uint32, error) {
	sum := uint32(0)
	for row, order := range orders {
		if err := check(order); err != nil {
			return 0, Rejected{row, err}
		}
		cost, err := charge(order)
		if err != nil {
			return 0, Rejected{row, err}
		}
		if cost > math.MaxUint32-sum {
			return 0, Rejected{row, Full}
		}
		sum += cost
	}
	return sum, nil
}

// Program
func (reason Reason) Error() string {
	return [...]string{"no quantity", "too large", "bad discount", "full"}[reason]
}

func (rejected Rejected) Error() string {
	return fmt.Sprintf("row %d: %v", rejected.row, rejected.reason)
}

func main() {
	in := bufio.NewReader(os.Stdin)
	var orders []Order
	for {
		var order Order
		if _, err := fmt.Fscan(in, &order.quantity, &order.price, &order.discount); err != nil {
			break
		}
		orders = append(orders, order)
	}
	sum, err := total(orders)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(sum)
}
