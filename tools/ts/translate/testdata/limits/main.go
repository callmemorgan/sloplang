// Stops in the way that its argument asks for, or by using up the heap.
package main

import (
	"errors"
	"math"
	"os"
	"sync"
	"unsafe"
)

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

var calls int

func once() int {
	if calls++; calls > 1 {
		panic("called twice")
	}
	return calls
}

type giveUp struct{}
type words string

func stop() { panic(giveUp{}) }

func init() {
	if len(os.Args) > 1 && os.Args[1] == "start" {
		stop()
	}
}

type board struct {
	cells [64]int
	side  int
}

func sum(row [64]int) (n int) {
	for _, v := range row {
		n += v
	}
	return n
}

// reuse copies more arrays than the heap has room for. Go frees their memory.
func reuse() (n int) {
	grid := [][64]int{{1}, {2}}
	b := board{side: 3}
	p, q := &board{}, &board{}
	at := func(i int) int { return b.cells[i] + b.side }
	for x := 0.5; x < 1e6; x++ {
		if math.Floor(x) != x-0.5 || math.Abs(-x) != x {
			return 0
		}
	}
	for b := (board{}); b.side < 20000; b.side++ {
		side := func() int { return b.side % 2 }
		for _, row := range grid {
			n += sum(row)
		}
		if *p == *q {
			n += at(b.side%64) + side()
		}
		var c board
		c.side = n
		n = c.side + c.cells[0]
	}
	return n
}

func main() {
	defer func() {
		switch recover().(type) {
		case giveUp, words:
			os.Stdout.WriteString("not caught during the start\n")
		}
	}()
	if len(os.Args) > 1 && os.Args[1] == "exit" {
		os.Exit(-1)
	}
	if len(os.Args) > 1 {
		var none *[16]byte
		var list any = []int{1}
		bytes := []byte("0123456789")
		same := false
		switch os.Args[1] {
		case "deep":
			same = fill(1000) == 0
		case "nil":
			same = len(none[:]) == 0
		case "inside":
			same = (*[4]byte)(bytes[1:])[0] == '1'
		case "index":
			_ = bytes[len(os.Args)+20]
		case "empty":
			var used [3]struct{}
			used[len(os.Args)+20] = struct{}{}
		case "compare":
			same = list == list
		case "key":
			same = map[any]bool{}[list]
		case "reuse":
			same = reuse() == 130000
		case "go":
			go stop()
		case "words":
			go func() { panic(words("nobody listens")) }()
		case "panic":
			panic([1]int{once()}[0])
		case "shift":
			same = 1<<(len(os.Args)-9) == 0
		case "target":
			same = errors.As(errors.ErrUnsupported, &bytes)
		case "text":
			same = unsafe.String(&bytes[0], len(os.Args)-9) == ""
		case "unlock":
			var lock sync.Mutex
			lock.Lock()
			lock.Unlock()
			lock.Unlock()
		case "reader":
			var lock sync.RWMutex
			lock.Lock()
			lock.RUnlock()
		case "writer":
			var lock sync.RWMutex
			lock.RLock()
			lock.Unlock()
		case "done":
			var group sync.WaitGroup
			group.Add(1)
			group.Done()
			group.Done()
		}
		os.Stdout.WriteString(map[bool]string{false: "no\n", true: "yes\n"}[same])
		return
	}
	s := []int{}
	for {
		s = append(s, len(s))
	}
}
