//go:build go1.21

package main

// shared runs loops whose rounds share their variables, because the build tag
// asks for a Go from before 1.22.
func shared() (n int) {
	var all []func() int
	for i := 0; i < 3; i++ {
		all = append(all, func() int { i += 10; return i })
	}
	for _, list := range [][2]int{{4}, {5}} {
		all = append(all, func() int { return list[0] })
	}
	for _, f := range all {
		n = n*100 + f()
	}
	return n
}
