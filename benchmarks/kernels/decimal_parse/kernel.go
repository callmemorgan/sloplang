package main

import (
	"fmt"
	"io"
	"math"
	"os"
)

type Kind int

const (
	Empty Kind = iota
	BadDigit
	TooBig
)

type Bad struct {
	kind Kind
	at   int
}

// Extend a negative total by one digit, so the smallest value also fits.
func extend(n int64, digit uint8) (int64, bool) {
	if n < math.MinInt64/10 {
		return 0, false
	}
	n *= 10
	if n < math.MinInt64+int64(digit) {
		return 0, false
	}
	return n - int64(digit), true
}

// Parse src[lo..hi] as a signed decimal. Errors carry a byte offset.
func number(src []byte, lo, hi int) (int64, error) {
	minus := lo < hi && src[lo] == '-'
	start := lo
	if minus {
		start = lo + 1
	}
	if start == hi {
		return 0, Bad{Empty, lo}
	}
	n := int64(0)
	for i := start; i < hi; i++ {
		c := src[i]
		if c < '0' || c > '9' {
			return 0, Bad{BadDigit, i}
		}
		next, ok := extend(n, c-'0')
		if !ok {
			return 0, Bad{TooBig, lo}
		}
		n = next
	}
	if minus {
		return n, nil
	}
	if n == math.MinInt64 {
		return 0, Bad{TooBig, lo}
	}
	return -n, nil
}

// Add one number per line. The last newline is optional.
func sum(src []byte) (int64, error) {
	total := int64(0)
	lo := 0
	for lo < len(src) {
		hi := lo
		for hi < len(src) && src[hi] != '\n' {
			hi++
		}
		n, err := number(src, lo, hi)
		if err != nil {
			return 0, err
		}
		if n > 0 && total > math.MaxInt64-n || n < 0 && total < math.MinInt64-n {
			return 0, Bad{TooBig, lo}
		}
		total += n
		lo = hi + 1
	}
	return total, nil
}

// Program
func (bad Bad) Error() string {
	reasons := [...]string{"empty number", "bad digit", "too big"}
	return fmt.Sprint(reasons[bad.kind], " at ", bad.at)
}

func main() {
	src, err := io.ReadAll(os.Stdin)
	if err != nil {
		panic(err)
	}
	total, err := sum(src)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(total)
}
