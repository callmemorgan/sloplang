//go:build go1.22

package main

// newer has variables for each round, because the build tag asks for Go 1.22.
func newer() (n int) {
	var all []func() int
	for i := 0; i < 3; i++ {
		all = append(all, func() int { return i })
	}
	for _, x := range []int{4, 5} {
		all = append(all, func() int { return x })
	}
	for _, f := range all {
		n = n*10 + f()
	}
	return n
}
