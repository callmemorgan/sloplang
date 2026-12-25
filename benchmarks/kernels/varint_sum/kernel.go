package main

import (
	"fmt"
	"io"
	"os"
)

type Kind int

const (
	Truncated Kind = iota
	TooLong
)

type Bad struct {
	kind Kind
	at   int
}

// Read one number, low seven bits first, and move past it.
func decode(src []byte, at int) (uint64, int, error) {
	start := at
	value := uint64(0)
	for shift := 0; at < len(src); shift += 7 {
		b := src[at]
		at++
		if shift == 63 && b > 1 {
			return 0, at, Bad{TooLong, start}
		}
		value |= uint64(b&127) << shift
		if b < 128 {
			return value, at, nil
		}
	}
	return 0, at, Bad{Truncated, start}
}

// Add every number. The total wraps at 64 bits.
func sum(src []byte) (uint64, error) {
	total := uint64(0)
	at := 0
	for at < len(src) {
		value, next, err := decode(src, at)
		if err != nil {
			return 0, err
		}
		total += value
		at = next
	}
	return total, nil
}

// Program
func (bad Bad) Error() string {
	reasons := [...]string{"truncated", "too long"}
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
