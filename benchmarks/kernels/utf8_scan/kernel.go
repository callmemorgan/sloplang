package main

import (
	"fmt"
	"io"
	"os"
)

type Kind int

const (
	Invalid Kind = iota
	Truncated
)

type Bad struct {
	kind Kind
	at   int
}

type Rest struct {
	need   int
	lo, hi uint8
}

// Tell how many bytes follow a lead byte, and which values the next one may have.
func lead(c uint8, at int) (Rest, error) {
	if c < 194 || c > 244 {
		return Rest{}, Bad{Invalid, at}
	}
	rest := Rest{3, 128, 191}
	if c < 224 {
		rest.need = 1
	} else if c < 240 {
		rest.need = 2
	}
	switch c {
	case 224:
		rest.lo = 160
	case 240:
		rest.lo = 144
	case 237:
		rest.hi = 159
	case 244:
		rest.hi = 143
	}
	return rest, nil
}

// Count Unicode scalar values. An error tells where the bad sequence starts.
func count(src []byte) (int, error) {
	var rest Rest
	start, total := 0, 0
	for i, c := range src {
		if rest.need > 0 {
			if c < rest.lo || c > rest.hi {
				return 0, Bad{Invalid, start}
			}
			rest = Rest{rest.need - 1, 128, 191}
		} else if c > 127 {
			next, err := lead(c, i)
			if err != nil {
				return 0, err
			}
			rest = next
			start = i
		}
		if rest.need == 0 {
			total++
		}
	}
	if rest.need > 0 {
		return 0, Bad{Truncated, start}
	}
	return total, nil
}

// Program
func (bad Bad) Error() string {
	reasons := [...]string{"invalid", "truncated"}
	return fmt.Sprint(reasons[bad.kind], " at ", bad.at)
}

func main() {
	src, err := io.ReadAll(os.Stdin)
	if err != nil {
		panic(err)
	}
	total, err := count(src)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(total)
}
