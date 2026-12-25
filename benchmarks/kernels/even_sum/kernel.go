package main

import (
	"bufio"
	"fmt"
	"math"
	"os"
)

type Overflow struct{ row int }

// Add the even numbers. An error carries the row that overflowed the total.
func sum_even(xs []int32) (int32, error) {
	total := int64(0)
	for row, x := range xs {
		if x%2 == 0 {
			total += int64(x)
			if total < math.MinInt32 || total > math.MaxInt32 {
				return 0, Overflow{row}
			}
		}
	}
	return int32(total), nil
}

// Program
func (e Overflow) Error() string {
	return fmt.Sprint("overflow at row ", e.row)
}

func main() {
	in := bufio.NewReader(os.Stdin)
	var xs []int32
	for {
		var x int32
		if _, err := fmt.Fscan(in, &x); err != nil {
			break
		}
		xs = append(xs, x)
	}
	total, err := sum_even(xs)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(total)
}
