// Written for a Go from before 1.22, when a loop had one variable for all of
// its rounds.
package main

import (
	"fmt"
	"strings"
)

func main() {
	var fs []func() int
	for i := 0; i < 3; i++ {
		fs = append(fs, func() int { i++; return i })
	}
	var ps []*string
	for k, s := range []string{"a", "b", "c"} {
		fs = append(fs, func() int { return k * 100 })
		ps = append(ps, &s)
	}
	for _, f := range fs {
		fmt.Print(f(), " ")
	}
	for _, p := range ps {
		fmt.Print(*p, " ")
	}
	fmt.Println(newer(), strings.Repeat("=", 200))
}
