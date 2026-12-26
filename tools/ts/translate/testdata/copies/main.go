// Runs parts of a job in copies of the program. Only Slop has the slop package.
package main

import (
	"fmt"
	"os"
	"slop"
	"strings"
)

type node struct {
	name string
	next *node
}

var seen = map[string]int{"start": 1}

func main() {
	list := &node{name: "a"}
	base := 40
	show := func(what string, n int, f func(int) string) {
		out, ok := slop.Copies(n, f)
		fmt.Println(what, ok, len(out), strings.Join(out, "|"))
	}
	show("order", 3, func(i int) string {
		base += i
		seen["copy"] += i
		list.next = &node{name: strings.Repeat("b", i)}
		return fmt.Sprint(base, " ", len(seen), seen["copy"], list.name, list.next.name)
	})
	fmt.Println(base, len(seen), list.next == nil)
	show("none", 0, func(i int) string { return "x" })
	show("empty", 2, func(i int) string { return "" })
	show("panic", 3, func(i int) string {
		if i == 1 {
			panic("not shown")
		}
		return "ok"
	})
	show("print", 1, func(i int) string {
		fmt.Println("not shown")
		return "ok"
	})
	show("write", 1, func(i int) string { return fmt.Sprint(os.WriteFile("copies-test.tmp", nil, 0o644)) })
	_, err := os.Stat("copies-test.tmp")
	fmt.Println(err != nil)
	show("nested", 2, func(i int) string {
		into := i * 10
		inner, ok := slop.Copies(3, func(k int) string {
			into += k
			if i == 1 && k == 2 {
				panic("no")
			}
			return fmt.Sprint(into)
		})
		return fmt.Sprint(inner, ok, into)
	})
	show("again", 2, func(i int) string { return strings.Repeat("ab", i+1) })
	big, ok := slop.Copies(4, func(i int) string { return strings.Repeat(fmt.Sprint(i), 100000) })
	fmt.Println(ok, len(strings.Join(big, "")), big[3][99999:])
}
