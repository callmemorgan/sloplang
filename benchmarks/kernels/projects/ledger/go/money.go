package main

import (
	"fmt"
	"strings"
)

// The highest balance in cents. Multiplied by any rate, it still fits in 64 bits.
const maxBalance uint64 = 100_000_000_000_000

// Read a number like 12.05 as hundredths. With up to 13 digits before the point, it always fits.
func readHundredths(field string) (uint64, bool) {
	whole, decimals, _ := strings.Cut(field, ".")
	if len(whole) == 0 || len(whole) > 13 || len(decimals) != 2 {
		return 0, false
	}
	hundredths := uint64(0)
	for _, c := range []byte(whole + decimals) {
		if c < '0' || c > '9' {
			return 0, false
		}
		hundredths = hundredths*10 + uint64(c-'0')
	}
	return hundredths, true
}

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
	return fmt.Sprintf("%d.%02d", cents/100, cents%100)
}
