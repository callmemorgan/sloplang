// Uses up the stack when asked to, and the heap otherwise.
package main

import "os"

func fill(n int) int {
	var a [100]int
	p := &a
	for i := range p {
		p[i] = n
	}
	if n == 0 {
		return p[3]
	}
	return fill(n-1) + p[5]
}

func main() {
	if len(os.Args) > 1 {
		os.Stdout.WriteString([]string{"deep\n", "bad\n"}[fill(1000)&1])
	}
	s := []int{}
	for {
		s = append(s, len(s))
	}
}
