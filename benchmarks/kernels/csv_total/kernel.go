package main

import (
	"bytes"
	"fmt"
	"io"
	"math"
	"os"
	"strconv"
)

type Kind int

const (
	MissingColumn Kind = iota
	BadNumber
	TooBig
	OpenQuote
)

type Bad struct {
	kind Kind
	row  int
}

type State int

const (
	Start State = iota
	Plain
	Quoted
	Closed
)

// Append one decimal digit.
func extend(n uint64, digit uint8) (uint64, bool) {
	if n > (math.MaxUint64-uint64(digit))/10 {
		return 0, false
	}
	return n*10 + uint64(digit), true
}

// Add the number from a finished field.
func add(sum, n uint64, empty bool, row int) (uint64, error) {
	if empty {
		return 0, Bad{BadNumber, row}
	}
	if n > math.MaxUint64-sum {
		return 0, Bad{TooBig, row}
	}
	return sum + n, nil
}

// Sum one column. An error carries the row of the first mistake.
func total(src []byte, column int) (uint64, error) {
	var sum, n uint64
	empty := true
	state := Start
	field, row := 0, 0
	for _, c := range src {
		switch {
		case state != Quoted && (c == ',' || c == '\n'):
			if field == column {
				next, err := add(sum, n, empty, row)
				if err != nil {
					return 0, err
				}
				sum = next
				n = 0
				empty = true
			}
			state = Start
			if c == ',' {
				field++
			} else if field < column {
				return 0, Bad{MissingColumn, row}
			} else {
				field = 0
				row++
			}
		case state == Start && c == '"':
			state = Quoted
		case state == Quoted && c == '"':
			state = Closed
		default:
			if field == column {
				if state == Closed || c < '0' || c > '9' {
					return 0, Bad{BadNumber, row}
				}
				next, ok := extend(n, c-'0')
				if !ok {
					return 0, Bad{TooBig, row}
				}
				n = next
				empty = false
			}
			if state == Closed && c == '"' {
				state = Quoted
			} else if state != Quoted {
				state = Plain
			}
		}
	}
	if state == Quoted {
		return 0, Bad{OpenQuote, row}
	}
	if field == 0 && state == Start {
		return sum, nil
	}
	if field < column {
		return 0, Bad{MissingColumn, row}
	}
	if field == column {
		return add(sum, n, empty, row)
	}
	return sum, nil
}

// Program
func (bad Bad) Error() string {
	reasons := [...]string{"missing column", "bad number", "too big", "open quote"}
	return fmt.Sprint(reasons[bad.kind], " at row ", bad.row)
}

func main() {
	input, err := io.ReadAll(os.Stdin)
	if err != nil {
		panic(err)
	}
	first, src, _ := bytes.Cut(input, []byte("\n"))
	column, err := strconv.Atoi(string(first))
	if err != nil {
		panic(err)
	}
	sum, err := total(src, column)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(sum)
}
