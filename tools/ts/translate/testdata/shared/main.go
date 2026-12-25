// Has copies of the program build one result together. Only Slop has the slop
// package.
package main

import (
	"fmt"
	"slices"
	"slop"
	"strings"
	"unsafe"
)

type tree struct {
	name  string
	id    int
	seen  map[string]int
	size  func(string) int
	add   func(int) int
	left  *tree
	parts []*tree
	any   any
}

type table struct {
	next int
	ids  int
	made []*tree
	by   []int
	log  []int
}

var old = map[string]int{"old": 1}
var spare = make([]int, 1, 100)

func length(s string) int { return len(s) }
func double(s string) int { return 2 * len(s) }

// grow makes a tree and has maps drop and regain keys on the way, so that they
// free blocks and record cleanups.
func grow(t *table, name string, depth int) *tree {
	n := len(name)
	g := &tree{name: name, id: slop.Add(&t.ids, 1), seen: map[string]int{}, size: length, any: name + "!"}
	if depth%2 == 1 {
		g.size = double
	}
	g.add = func(k int) int { n += k; return n }
	for i := range 40 {
		g.seen[fmt.Sprint(name, i%20)] += i
		if i%3 == 0 {
			delete(g.seen, fmt.Sprint(name, i/2))
		}
	}
	for i := range depth {
		g.parts = append(g.parts, grow(t, name+string(rune('a'+i)), depth-1))
	}
	if depth > 0 {
		g.left = g.parts[0]
	}
	return g
}

func (g *tree) count(ids map[int]bool) (n int) {
	ids[g.id] = true
	want := map[string]int{}
	for i := range 40 {
		want[fmt.Sprint(g.name, i%20)] += i
		if i%3 == 0 {
			delete(want, fmt.Sprint(g.name, i/2))
		}
	}
	if had := g.add(0); had < len(g.name) || g.add(2) != had+2 || len(want) != len(g.seen) || g.any != any(g.name+"!") {
		return -1 << 30
	}
	for k, v := range want {
		if g.seen[k] != v {
			return -1 << 30
		}
	}
	n = g.size("xyz")
	for _, p := range g.parts {
		n += p.count(ids)
	}
	return n
}

// run has the copies take numbers until none are left.
func run(jobs int, work func(t *table, me, i int)) (*table, bool) {
	var t *table
	ok := slop.Share(4, func() {
		t = &table{made: make([]*tree, jobs), by: make([]int, 1<<20)}
	}, func(me int) {
		for i := slop.Add(&t.next, 1); i < jobs; i = slop.Add(&t.next, 1) {
			work(t, me, i)
		}
	})
	return t, ok
}

func check(what string, t *table, ok bool) {
	if !ok {
		fmt.Println(what, ok)
		return
	}
	ids, sum := map[int]bool{}, 0
	for i, g := range t.made {
		if g.name != fmt.Sprint("tree", i, " of ", what) {
			fmt.Println("wrong name", g.name)
		}
		sum += g.count(ids)
	}
	fmt.Println(what, ok, sum, len(ids) == t.ids, len(old), old["old"], spare)
}

type failure struct{ why string }

// valid has the compiler keep going after a failure, so that it can recover.
func valid(f func()) (ok bool) {
	defer func() {
		if e, is := recover().(failure); is {
			ok = e.why == ""
		}
	}()
	f()
	return true
}

// before has the caller fill maps and make texts while the memory is shared.
func before() {
	type made struct {
		name string
		seen map[int]int
	}
	var all []made
	var grown map[int]int
	var name string
	ok := slop.Share(4, func() {
		grown, all = map[int]int{}, make([]made, 4)
		for i := range 100 {
			grown[i] = i
		}
		name = fmt.Sprint("a new text ", len(grown))
	}, func(me int) {
		m := made{fmt.Sprint("copy ", me, " after ", name), map[int]int{}}
		for i := range 30 {
			m.seen[i] = me*100 + i
		}
		all[me] = m
	})
	good := 0
	for me, m := range all {
		for i, n := range m.seen {
			if n == me*100+i && len(m.seen) == 30 && grown[i] == i {
				good++
			}
		}
		fmt.Println(m.name)
	}
	fmt.Println("before", ok, good)
}

// many shares memory until too little is left. Then the caller does the work.
func many() {
	shared, sum := 0, 0
	for i := range 1000 {
		var a []int
		if slop.Share(4, func() { a = make([]int, 4) }, func(me int) { a[me] = i }) {
			shared++
		} else {
			a = []int{i, i, i, i}
		}
		sum += a[0] + a[3]
	}
	fmt.Println("many", shared > 20 && shared < 1000, sum)
}

func main() {
	before()
	freed := map[int]int{}
	for i := range 5000 {
		freed[i] = i
	}
	clear(freed)
	plant := func(what string) func(t *table, me, i int) {
		return func(t *table, me, i int) {
			old["old"], old[fmt.Sprint(me)] = i, i // Only this copy sees it.
			t.made[i] = grow(t, fmt.Sprint("tree", i, " of ", what), 4)
		}
	}
	t, ok := run(60, plant("first"))
	check("first", t, ok)
	kept := t
	// Everything goes on as usual, also with what the copies made.
	kept.made[3].seen["new"] = 1
	delete(kept.made[3].seen, "new")
	for i := range 3000 {
		kept.made[5].seen[fmt.Sprint(i, "more")] = i
	}
	for i := range 3000 {
		delete(kept.made[5].seen, fmt.Sprint(i, "more"))
	}
	check("first", t, ok)
	for _, how := range []string{"panics", "prints", "reads outside", "fills the heap"} {
		var bad []string
		_, ok = run(60, func(t *table, me, i int) {
			plant(how)(t, me, i)
			if i == 41 {
				switch how {
				case "panics":
					panic(how)
				case "prints":
					fmt.Println("not shown")
				case "reads outside":
					bad[i] = "x"
				default:
					for {
						bad = append(bad, make([]string, 1<<18)...)
					}
				}
			}
		})
		// The same texts get their numbers again, now for good.
		fmt.Println(how, ok, slop.TextID(fmt.Sprint("tree", 7, " of ", how)) == slop.TextID("tree7 of "+how))
	}
	check("first", kept, true)
	t, ok = run(9, plant("again"))
	check("again", t, ok)
	check("first", kept, true)
	// All copies give a text the same number, and nobody waits for long.
	t, ok = run(4, func(t *table, me, i int) {
		for k := range 2000 {
			s := fmt.Sprint("text ", (k*7+me*1231)%2000, strings.Repeat("x", k%2*300))
			slop.Claim(&t.by[slop.TextID(s)], slop.Add(&t.ids, 1)+1)
		}
		if i > 0 {
			slop.Add(&t.log[0], 1)
		}
	})
	fmt.Println("no log", ok)
	t, ok = run(4, func(t *table, me, i int) {
		for k := range 2000 {
			k = (k*7 + me*1231) % 2000
			s := fmt.Sprint("text ", k, strings.Repeat("x", k%2*300))
			slop.Claim(&t.by[slop.TextID(s)], k+1)
		}
		if me == 0 {
			slop.Add(&t.ids, 1)
		}
		for slop.Wait(&t.ids, 0) == 0 {
		}
	})
	n := 0
	for k := range 2000 {
		if t.by[slop.TextID(fmt.Sprint("text ", k, strings.Repeat("x", k%2*300)))] == k+1 {
			n++
		}
	}
	fmt.Println("numbers", ok, n, 2000 == len(slices.DeleteFunc(t.by, func(k int) bool { return k == 0 })))
	_, ok = run(1, func(t *table, me, i int) {
		if slop.Share(1, func() {}, func(int) {}) {
			panic("nested")
		}
	})
	fmt.Println("nested", ok)
	start := make([]int, 1)
	_, ok = run(4, func(t *table, me, i int) {
		if big := make([]int, 1<<22); i == 2 {
			panic(failure{fmt.Sprint("a copy with ", len(big))})
		}
		for slop.Wait(&t.ids, 0) == 0 { // Only the end of the failed copy ends this.
		}
	})
	fmt.Println("fails", ok, valid(func() { panic(failure{"here"}) }), valid(func() {}))
	if near := make([]int, 1); uintptr(unsafe.Pointer(&near[0]))-uintptr(unsafe.Pointer(&start[0])) > 8<<20 {
		fmt.Println("the failed copies left something behind")
	}
	many()
}
