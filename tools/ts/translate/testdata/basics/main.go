// Exercises the parts of Go that the translator has to get right.
package main

import (
	"fmt"
	"maps"
	"slices"
	"sort"
	"strings"
)

type Kind int16

const (
	KindA Kind = iota
	KindB
	KindC
)

func (k Kind) String() string { return [...]string{"A", "B", "C"}[k] }

type Shape interface {
	Area() int
	Name() string
}
type base struct{ name string }

func (b *base) Name() string { return b.name }

type Rect struct {
	base
	W, H int
}

func (r *Rect) Area() int { return r.W * r.H }

type Sq struct{ s int }

func (s Sq) Area() int    { return s.s * s.s }
func (s Sq) Name() string { return "sq" }

type List[T any] struct {
	items []T
}

func (l *List[T]) Push(x T) *T {
	l.items = append(l.items, x)
	return &l.items[len(l.items)-1]
}
func (l *List[T]) Each(f func(int, T) bool) {
	for i, x := range l.items {
		if !f(i, x) {
			return
		}
	}
}
func (l *List[T]) All() func(yield func(T) bool) {
	return func(yield func(T) bool) {
		for _, x := range l.items {
			if !yield(x) {
				return
			}
		}
	}
}

func Map[T, U any](xs []T, f func(T) U) []U {
	var out []U
	for _, x := range xs {
		out = append(out, f(x))
	}
	return out
}

type Pt struct{ X, Y int }

func divmod(a, b int) (q, r int, err error) {
	if b == 0 {
		err = fmt.Errorf("divide %d by zero", a)
		return
	}
	return a / b, a % b, nil
}

func deferred() (s string) {
	defer func() { s += " end" }()
	for i := 0; i < 3; i++ {
		defer func(n int) { s += fmt.Sprint(n) }(i)
	}
	s = "start "
	return s + "mid "
}

func find(l *List[string], want string) int {
	i := 0
	for x := range l.All() {
		if x == want {
			return i
		}
		if x == "skip" {
			continue
		}
		i++
	}
	return -1
}

func labels() string {
	var b strings.Builder
outer:
	for i := 0; i < 5; i++ {
		for j := range 5 {
			switch {
			case j == 2:
				continue outer
			case i == 3:
				break outer
			case i == 1:
				break
			default:
				fmt.Fprintf(&b, "%d%d ", i, j)
			}
		}
	}
	return b.String()
}

func sw(n int) string {
	switch n {
	case 1, 2:
		return "small"
	case 3:
		fallthrough
	case 4:
		return "mid"
	}
	switch x := n * 2; {
	case x > 100:
		return "huge"
	}
	return "other"
}

func describe(x any) string {
	switch v := x.(type) {
	case nil:
		return "nil"
	case int:
		return fmt.Sprintf("int %d", v+1)
	case string:
		return "string " + v
	case Shape:
		return "shape " + v.Name()
	case []int:
		return fmt.Sprintf("ints %d", len(v))
	case Pt, *Pt:
		return "pt"
	case error:
		return v.Error()
	}
	return "?"
}

var table = map[string]int{"one": 1, "two": 2}
var order = []string{"b", "c", "a"}

type tree struct {
	left, right *tree
	v           int
}

func (t *tree) insert(v int) *tree {
	if t == nil {
		return &tree{v: v}
	}
	if v < t.v {
		t.left = t.left.insert(v)
	} else {
		t.right = t.right.insert(v)
	}
	return t
}
func (t *tree) walk(f func(int)) {
	if t != nil {
		t.left.walk(f)
		f(t.v)
		t.right.walk(f)
	}
}

func side1(n int) int        { return n + 1 }
func side(p *int, v int) int { *p = *p*10 + v; return v }

type counter struct {
	n    int
	last [3]int
}

// The closure outlives this function, and nothing changes first after it.
func keepsLocal(x int) func() int {
	var first, box counter
	first.n = x
	for i := range 3 {
		box.last[i] = i * x
	}
	p := &box
	p.n++
	return func() int { return first.n + box.last[2] + box.n }
}

func grows() (int, int) {
	m := map[int]string{}
	var kept []map[string]int
	for i := range 300 {
		m[i*7] = fmt.Sprint(i)
		kept = append(kept, map[string]int{fmt.Sprint(i): i, "x": 1})
	}
	sum := 0
	for i, k := range kept {
		sum += k[m[i*7]] + k["x"]
	}
	s := append([]int{1, 2}, make([]int, 5)...)
	t := append(s[:1], make([]int, 3)...)
	return sum, len(m) + s[1] + len(t)
}

// Maps grow, lose entries and get cleared, with one and two words to a key.
func churn() {
	type pair struct{ a, b int }
	narrow, wide, set := map[int]int{}, map[pair]string{}, map[string]struct{}{}
	seed := uint32(7)
	for i := range 6000 {
		seed = seed*1664525 + 1013904223
		k := int(seed>>8) % 300
		switch seed >> 28 {
		case 0, 1, 2, 3, 4:
			delete(narrow, k)
			delete(wide, pair{k % 9, k})
			delete(set, fmt.Sprint("k", k))
		default:
			narrow[k] += i
			wide[pair{k % 9, k}] += string(rune('a' + i%26))
			set[fmt.Sprint("k", k)] = struct{}{}
		}
		if i%2500 == 2499 {
			fmt.Println(len(narrow), len(wide), len(set))
			clear(narrow)
			if _, ok := narrow[k]; ok || len(narrow) != 0 {
				fmt.Println("not cleared")
			}
		}
	}
	sum, text := 0, 0
	for k, v := range narrow {
		sum += k * v
		if w := wide[pair{k % 9, k}]; w == "" {
			fmt.Println("missing", k)
		}
	}
	for k, v := range wide {
		text += k.b * len(v)
		if _, ok := set[fmt.Sprint("k", k.b)]; !ok || k.a != k.b%9 {
			fmt.Println("wrong", k)
		}
	}
	names := slices.Sorted(maps.Keys(set))
	// Room for eight and one entry is too few for a table.
	few := map[int]int{}
	for i := range 6 {
		few[i] = i
	}
	clear(few)
	few[3] = 4
	clear(few)
	fmt.Println(len(few), few[3])
	clear(wide)
	for i := range 20 {
		for j := range i % 5 {
			wide[pair{i, j}] = "x"
		}
		if len(wide) != i%5 || wide[pair{i, i % 5}] != "" || i%5 > 0 && wide[pair{i, 0}] != "x" {
			fmt.Println("few entries", i, len(wide))
		}
		clear(wide)
		if len(wide) != 0 || wide[pair{i, 0}] != "" {
			fmt.Println("still there", i)
		}
	}
	fmt.Println(sum, text, len(names), names[0], names[len(names)-1])
}

// A loop sees every entry once, unless the loop deletes it first.
func edits() {
	for size := 1; size < 40; size++ {
		m := map[int]bool{}
		for i := range size {
			m[i] = true
		}
		seen := map[int]int{}
		turns := 0
		for k := range m {
			seen[k]++
			delete(m, k)
			if turns++; turns < 200 {
				m[1000+turns] = true
				m[2000+turns] = true
				delete(m, 2000+turns)
			}
		}
		for i := range size {
			if seen[i] != 1 {
				fmt.Println("entry", i, "of", size, "seen", seen[i])
			}
		}
	}
}

// Stay in one range iteration for more cleanups than the translated
// program's recursion limit. Only the original key survives.
func manyCleanups() {
	m := make(map[int]int)
	m[1] = 1
	seen := 0
	for k := range m {
		if k == 1 {
			for i := 0; i < 3010000; i++ {
				m[2] = i
				delete(m, 2)
			}
		}
		seen += k
	}
	if seen != 1 || len(m) != 1 || m[1] != 1 {
		fmt.Println("lost map entry after cleanups", seen, len(m), m[1])
	}
}

// Loops over the library's list and map functions.
func overLists(xs []int) (out []int) {
outer:
	for i, x := range slices.Backward(xs) {
		for v := range slices.Values(xs) {
			if v == x {
				continue outer
			}
			if v > 6 {
				break outer
			}
			defer func() { out = append(out, i*v) }()
		}
	}
	for i := range slices.All(xs) {
		if i == 2 {
			return append(out, i)
		}
	}
	return nil
}

func same(a, b func(int) int) bool { return fmt.Sprintf("%d", a(3)) == fmt.Sprintf("%d", b(3)) }

func waits() string {
	done := make(chan struct{})
	order := ""
	func() {
		defer close(done)
		order += "work "
	}()
	<-done
	return order + "done"
}

// Keys and values without any size still make an entry.
func noSize() {
	unit, counts, list := map[struct{}]struct{}{}, map[struct{}]int{}, map[[0]int][0]int{}
	_, ok := unit[struct{}{}]
	fmt.Println(len(unit), ok)
	for range 3 {
		unit[struct{}{}] = struct{}{}
		counts[struct{}{}] += 2
		list[[0]int{}] = [0]int{}
	}
	_, ok = unit[struct{}{}]
	fmt.Println(len(unit), ok, counts[struct{}{}], len(list))
	for range unit {
		delete(unit, struct{}{})
	}
	delete(list, [0]int{})
	fmt.Println(len(unit), len(list))
	unit[struct{}{}] = struct{}{}
	clear(unit)
	fmt.Println(len(unit))
}

// Empty elements need no room even at the largest representable length.
func emptyElements() {
	for _, n := range []int{0, 1, 2, 257, int(^uint(0)>>1) - 1} {
		s := make([]struct{}, n)
		s = append(s, struct{}{})
		fmt.Println(n, len(s), cap(s))
	}
	s := make([][0]int, 1, 5)
	s = append(s, make([][0]int, 3)...)
	fmt.Println(len(s), cap(s))
	s = append(s, s...)
	fmt.Println(len(s), cap(s))
}

// Keys of many words must not touch anything else.
func wideKeys() {
	m := map[[70]int]int{}
	for i := range 20 {
		var k [70]int
		for j := range k {
			k[j] = i * j
		}
		m[k] = i
	}
	var k [70]int
	for j := range k {
		k[j] = 7 * j
	}
	v, ok := m[k]
	k[69]++
	_, wrong := m[k]
	fmt.Println(v, ok, wrong, len(m))
}

func twoValues() {
	total := 0
	for v := range maps.Values(map[string]int{"a": 1, "b": 2}) {
		total += v
	}
	f, g := side1, side1
	fmt.Println(total, same(f, g))
}

// narrow keeps the smallest and largest value of every small type in memory.
type narrow struct {
	a int8
	b int16
	c int32
	d uint8
	e uint16
	f uint32
}

func narrowValues() {
	all := []narrow{{-128, -32768, -2147483648, 0, 0, 0}, {127, 32767, 2147483647, 255, 65535, 4294967295}, {-1, -1, -1, 1, 1, 1}}
	small, seen := []int8{-128, -1, 0, 127}, map[int32]int16{-2147483648: -32768, -1: -1, 2147483647: 32767}
	for i := range all {
		n := &all[i]
		fmt.Println(n.a, n.b, n.c, n.d, n.e, n.f, n.a < 0, n.c == -1, seen[n.c], int64(n.c)+int64(n.f))
		n.a, n.b, n.c = n.a-1, n.b-1, n.c-1
		n.d, n.e, n.f = n.d+1, n.e+1, n.f+1
		var boxed any = n.b
		fmt.Println(n.a, n.b, n.c, n.d, n.e, n.f, boxed == any(int16(-2)))
	}
	for _, x := range small {
		fmt.Print(x, " ", uint8(x), " ", int32(x), " ", uint64(x), "\n")
	}
}

func main() {
	churn()
	narrowValues()
	edits()
	manyCleanups()
	fmt.Println(overLists([]int{5, 1, 4, 2, 9, 3}), overLists(nil))
	noSize()
	emptyElements()
	wideKeys()
	twoValues()
	singles()
	fmt.Println(waits())
	five, nine := keepsLocal(5), keepsLocal(9)
	fmt.Println(five(), nine(), five())
	fmt.Println(grows())
	fmt.Println(KindB, KindC, int(KindC))
	shapes := []Shape{&Rect{base{"r"}, 3, 4}, Sq{5}}
	for i, s := range shapes {
		fmt.Println(i, s.Name(), s.Area())
	}
	l := &List[string]{}
	*l.Push("x") = "y"
	l.Push("skip")
	l.Push("z")
	l.Each(func(i int, s string) bool { fmt.Print(i, s, ";"); return i < 1 })
	fmt.Println(find(l, "z"), find(l, "q"))
	total := 0
	add := func(n int) { total += n }
	for i := range 5 {
		add(i)
	}
	fmt.Println(total, strings.Join(Map([]int{1, 2, 3}, func(i int) string { return fmt.Sprintf("<%d>", i) }), ","))
	q, r, err := divmod(17, 5)
	fmt.Println(q, r, err)
	_, _, err = divmod(1, 0)
	fmt.Println(err)
	fmt.Println(deferred())
	fmt.Println(labels())
	fmt.Println(sw(2), sw(3), sw(4), sw(60), sw(9))
	for _, x := range []any{nil, 4, "s", shapes[0], shapes[1], []int{1, 2}, Pt{1, 2}, &Pt{}, err, 2.5} {
		fmt.Println(describe(x))
	}
	m := map[Pt]string{{1, 2}: "a", {3, 4}: "b"}
	m[Pt{5, 6}] = "c"
	delete(m, Pt{3, 4})
	fmt.Println(len(m), m[Pt{1, 2}], m[Pt{3, 4}] == "", m[Pt{5, 6}])
	table["three"] = 3
	table["one"]++
	sum := 0
	for k, v := range table {
		sum += v * len(k)
	}
	_, has := table["four"]
	fmt.Println(sum, has)
	sort.Strings(order)
	fmt.Println(strings.Join(order, ""))
	p := Pt{1, 2}
	pp := &p
	pp.X = 9
	p2 := p
	p2.Y = 7
	fmt.Println(p.X, p.Y, p2.X, p2.Y, p == p2, p2 == Pt{9, 7})
	var a [4]int
	b := a
	b[2] = 5
	fmt.Println(a[2], b[2], len(a))
	xs := []int{1, 2, 3, 4, 5}
	ys := xs[1:3]
	ys = append(ys, 99)
	fmt.Println(xs[3], len(ys), cap(ys))
	copy(xs[1:], xs)
	fmt.Println(xs[0], xs[1], xs[4])
	for i, c := range "aé✓" {
		fmt.Print(i, ":", c, " ")
	}
	fmt.Println(len("aé✓"), []byte("é")[0], string([]rune{233, 10003}))
	var u8 uint8 = 250
	u8 += 10
	var i32 int32 = 1 << 30
	i32 *= 4
	var u32 uint32 = 3
	u32 -= 5
	fmt.Println(u8, i32, u32, -7/2, -7%3, 7&^2, uint8(300&0xff), int8(u8-10))
	fmt.Println(-(u32 << 32), 5-(-(uint64(u32)<<64)*2), -(u8 << 8), -(i32 << 32))
	var root *tree
	for _, v := range []int{5, 2, 8, 1, 9, 3} {
		root = root.insert(v)
	}
	root.walk(func(v int) { fmt.Print(v, " ") })
	fmt.Println()
	n := 0
	arr := []int{side(&n, 1), side(&n, 2), side(&n, 3)}
	fmt.Println(n, arr[1])
	var fs []func() int
	for i := 0; i < 3; i++ {
		fs = append(fs, func() int { i += 10; return i })
	}
	for _, f := range fs {
		fmt.Print(f(), f(), " ")
	}
	fmt.Println()
	x, y := 1, 2
	x, y = y, x+y
	fmt.Println(x, y, min(3, 1, 2), max(2.5, 1))
	s := "text" // Slop's parser has a limit for calls inside each other.
	fmt.Println(len(s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s +
		s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s +
		s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s +
		s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s +
		s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s))
	size := func(s string) { fmt.Println(len(s)) }
	size(s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s + s)
	big := 1e21
	fmt.Println(-100 - float64(100*big))
	area := shapes[0].Area
	fmt.Println(area(), (*Rect).Area(&Rect{W: 2, H: 2}))
	fmt.Printf("%5d|%-5s|%05.1f|%x|%q|%v|%c\n", 42, "ab", 3.14159, 255, "hi\n", true, 'z')
}
