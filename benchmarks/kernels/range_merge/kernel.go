package main

import (
	"bufio"
	"fmt"
	"os"
)

type Interval struct{ lo, hi uint32 }

type Kind int

const (
	Reversed Kind = iota
	Unsorted
)

type Bad struct {
	kind Kind
	row  int
}

// Join half-open intervals that touch or overlap. They must be sorted by lo.
func merge(xs []Interval) ([]Interval, error) {
	var merged []Interval
	for i, x := range xs {
		if x.lo > x.hi {
			return nil, Bad{Reversed, i}
		}
		if i > 0 && x.lo < xs[i-1].lo {
			return nil, Bad{Unsorted, i}
		}
		n := len(merged)
		if n > 0 && x.lo <= merged[n-1].hi {
			merged[n-1].hi = max(merged[n-1].hi, x.hi)
		} else {
			merged = append(merged, x)
		}
	}
	return merged, nil
}

// Program
func (bad Bad) Error() string {
	reasons := [...]string{"reversed", "unsorted"}
	return fmt.Sprint(reasons[bad.kind], " at row ", bad.row)
}

func main() {
	in := bufio.NewReader(os.Stdin)
	out := bufio.NewWriter(os.Stdout)
	defer out.Flush()
	var xs []Interval
	for {
		var x Interval
		if _, err := fmt.Fscan(in, &x.lo, &x.hi); err != nil {
			break
		}
		xs = append(xs, x)
	}
	merged, err := merge(xs)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	for _, x := range merged {
		fmt.Fprintln(out, x.lo, x.hi)
	}
}
