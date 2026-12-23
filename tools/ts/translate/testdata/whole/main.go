// Arrays, structs that hold them and values in interfaces, copied and compared as wholes.
package main

import (
	"errors"
	"fmt"
	"math"
	"unique"
	"unsafe"
)

type pair struct {
	id [4]byte
	n  int
}

type outer struct {
	p pair
	q *pair
}

type deep struct {
	p    pair
	rows [2][3]int
	any  any
}

type big struct {
	a, b, c, d, e, f, g, h, i int
	id                        [4]byte
}

type num float64

type spot struct {
	x  float64
	on [2]float64
}

type fault struct {
	n int
	s string
}

func (f fault) Error() string { return f.s }

func (p pair) set(v byte) pair { p.id[1] = v; return p }
func (p *pair) put(v byte)     { p.id[1] = v }

func change(p pair) pair           { p.id[0] = 90; return p }
func two() (pair, [2]int)          { return pair{[4]byte{5, 6, 7, 8}, 9}, [2]int{3, 4} }
func keep(list ...pair) []pair     { return list }
func last(a [2]int, f func()) int  { f(); return a[1] }
func box(a [4]byte) any            { return a }
func eq[T comparable](a, b T) bool { return a == b }

func find[T comparable](list []T, x T) int {
	for i, y := range list {
		if x == y {
			return i
		}
	}
	return -1
}

// appends checks what a slice leaves behind when it has to move.
func appends() {
	s := make([]byte, 1, 2)
	kept := append(s, 'k')
	moved := append(s, 'a', 'b')
	fmt.Println(string(kept[1:]), string(moved[1:]), s[:2])
	n := make([]int, 1, 2)
	m := append(n, 5, 6)
	fmt.Println(n[:2], m)
	l := []int{1, 2, 3, 4, 5}
	l = append(l[:1], l[4], l[1], l[2])
	fmt.Println(l)
	g := [][2]int{{1, 2}, {3, 4}, {5, 6}}
	g = append(g[:1], g[2], g[1])
	fmt.Println(g[0][0], g[1][0], g[2][0])
	h := [][5]byte{{1}, {2}, {3}}
	h = append(h[:0], h[2], h[1], h[0])
	fmt.Println(h[0][0], h[1][0], h[2][0], len(h))
	p := []pair{{n: 1}, {n: 2}, {n: 3}}
	p = append(p[:0], p[2], p[1], p[0])
	fmt.Println(p[0].n, p[1].n, p[2].n)
	t := append([]string(nil), "a", "b", "c")
	t = append(t, t[2], t[0])
	fmt.Println(t, len(t))
	e := append([]struct{}{}, struct{}{}, struct{}{})
	b := append([]byte("0123456"), 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18)
	fmt.Println(len(e), b, len(b))
}

// pointers checks arrays that end inside a word of a slice.
func pointers() {
	b := []byte("abcdefghijklmnop")
	p := (*[5]byte)(b)
	fmt.Println(*p == [5]byte{'a', 'b', 'c', 'd', 'e'}, *p != [5]byte{'a', 'b', 'c', 'd', 'x'})
	*p = [5]byte{'1', '2', '3', '4', '5'}
	fmt.Println(string(b))
	seen := map[[5]byte]int{{'1', '2', '3', '4', '5'}: 7}
	fmt.Println(seen[*(*[5]byte)([]byte("12345678"))])
	wide := map[[11]byte]int{*(*[11]byte)([]byte("0123456789abcdef")): 8}
	fmt.Println(wide[[11]byte([]byte("0123456789a"))])
	q := (*[11]byte)(b)
	c := *q
	q[10] = '!'
	d := *q
	fmt.Println(string(c[:]), string(d[:]), c == d)
	*(*[11]byte)(b) = [11]byte{'z'}
	fmt.Println(b[0], b[10], b[11], b[15])
	b[4], b[12] = 'x', 'y'
	*(*[5]byte)(b[8:]) = *(*[5]byte)(b)
	fmt.Println(b)
	none := (*[0]byte)([]byte{})
	fmt.Println(none != nil, len(none), (*[0]byte)([]byte(nil)) == nil, (*[0]byte)(b[3:]) != nil)
	x := [2]pair{{id: *(*[4]byte)([]byte("wxyz!!!!")), n: 3}, {}}
	fmt.Println(x[0] == pair{id: [4]byte{'w', 'x', 'y', 'z'}, n: 3}, string(x[0].id[:]))
	var i any = *(*[3]byte)(b)
	fmt.Println(i == any([3]byte{'z'}), [2][3]byte{{1}, {2}} == [2][3]byte{{1}, {2, 0, 1}})
}

var left = []int{4, 2}

// next takes one size off the list.
func next() int {
	n := left[0]
	left = left[1:]
	return n
}

var shared = [3]int{1, 2, 3}

func touch() { shared[2] = 50 }

func bump() [3]int { shared[0]++; return shared }

func late() [2]int {
	a := [2]int{1, 2}
	defer func() { a[0] = 9 }()
	return a
}

func named() (a [2]int) {
	defer func() { a[0]++ }()
	return [2]int{5, 6}
}

var again func()

// With inlining, Go 1.27 returns the variable itself instead of its value.
//
//go:noinline
func counted() (a [2]int) {
	again = func() { a[0]++ }
	a = [2]int{5, 6}
	return
}

func copies() {
	p := pair{[4]byte{1, 2, 3, 4}, 1}
	q := p
	q.id[0] = 50
	fmt.Println(p.id[0], q.id[0])
	r := change(p)
	fmt.Println(p.id[0], r.id[0])
	s := p.set(7)
	fmt.Println(p.id[1], s.id[1])
	p.put(8)
	fmt.Println(p.id[1], q.id[1])
	o := outer{p: p, q: &p}
	o.p.id[2] = 60
	o.q.id[3] = 61
	fmt.Println(p.id[2], p.id[3], o.p.id[3])
	o2 := o
	o2.p.id[2] = 70
	fmt.Println(o.p.id[2], o2.p.id[2])
	l := keep(p, p)
	l[0].id[0] = 80
	fmt.Println(l[1].id[0], p.id[0])
	x := l[1]
	x.id[0] = 81
	fmt.Println(l[1].id[0])
	m := map[string]pair{"a": p}
	y := m["a"]
	y.id[0] = 83
	fmt.Println(m["a"].id[0], p.id[0])
	t, a := two()
	u, b := t, a
	u.id[0]++
	b[0]++
	fmt.Println(t.id[0], u.id[0], a[0], b[0])
	for _, v := range l {
		v.id[0] = 86
	}
	fmt.Println(l[0].id[0], l[1].id[0])
	v := big{id: [4]byte{1}}
	w := v
	w.id[0] = 2
	fmt.Println(v.id[0], w.id[0])
	c := make(chan pair, 2)
	c <- p
	p.id[0] = 87
	fmt.Println((<-c).id[0])
	n := [2]int{1, 2}
	in := pair{id: p.id}
	p.id[0]++
	fmt.Println(last(n, func() { n[1] = 88 }), n[1], in.id[0], p.id[0])
	fmt.Println(func(a [2]int, f func()) int { f(); return a[1] }(n, func() { n[1] = 89 }), n[1])
	d, e := bump(), bump()
	fmt.Println(d[0], e[0], late()[0], named()[0])
	j, _ := counted(), func() int { again(); return 0 }()
	fmt.Println(j[0])
	f, g := sized(4), sized(5)
	fmt.Println(f.list[0], g.list[0])
	counts()
}

type row struct{ list [1]int }

// sized has a len of its own.
func sized(n int) row {
	len := func(r row) row { return r }
	r := row{[1]int{n}}
	f := func() row { return len(r) }
	return f()
}

// counts changes a struct next to its array.
func counts() {
	p := pair{id: [4]byte{1, 2}}
	q := pair{p.id, 1}
	q.n++
	r, s := q, outer{p: q}
	p.id[0]++
	r.id[0] = 90
	q.n++
	s.p.n = 7
	t := s.p
	s.p.id[1] = 91
	fmt.Println(p.id[0], q.id[0], q.n, r.id[0], r.n, s.p.id[1], s.p.n, t.id[1], t.n)
	var all []pair
	for i := range 3 {
		u := q
		u.n += i
		all = append(all, u)
		q = pair{[4]byte{byte(i)}, 1}
		q.n--
	}
	for _, v := range all {
		v.n++
		fmt.Print(v.id[0], v.n, " ")
	}
	fmt.Println(q.id[0], q.n)
}

func swaps() {
	g := [3][2]int{{1, 2}, {3, 4}, {5, 6}}
	g[0], g[1] = g[1], g[0]
	fmt.Println(g[0][0], g[1][0])
	g[0], g[1], g[2] = g[1], g[2], g[0]
	fmt.Println(g[0][0], g[1][0], g[2][0])
	h := g[0]
	g[0][0] = 9
	fmt.Println(h[0])
	p, q := pair{n: 1, id: [4]byte{1}}, pair{n: 2, id: [4]byte{2}}
	p, q = q, p
	fmt.Println(p.id[0], q.id[0], p.n, q.n)
	p.id, q.id = q.id, p.id
	fmt.Println(p.id[0], q.id[0])
	n := [2]int{1, 2}
	n, m := [2]int{n[1], n[0]}, n
	fmt.Println(n[0], n[1], m[0], m[1])
	s := [][5]byte{{1}, {2}}
	s[0], s[1] = s[1], s[0]
	fmt.Println(s[0][0], s[1][0])
}

func interfaces() {
	switch (spot{x: 1}) {
	case struct {
		x  float64
		on [2]float64
	}{x: 1}:
		fmt.Println("the same fields")
	}
	a := [4]byte{1, 2, 3, 4}
	var x any = a
	a[0] = 9
	fmt.Println(x.([4]byte)[0], x == any(a), x == any([4]byte{1, 2, 3, 4}))
	a[0] = 1
	fmt.Println(x == any(a), any(a) == x, x != any(a), x == box(a), x == any([3]byte{1, 2, 3}))
	p, q := pair{[4]byte{1, 2, 3, 4}, 1}, pair{[4]byte{1, 2, 3, 4}, 1}
	fmt.Println(p == q, p != q, eq(p, q), find([]pair{{}, q}, p))
	q.id[3]++
	fmt.Println(p == q, p != q)
	q.id[3]--
	var i, j any = p, q
	fmt.Println(i == j, i == any(pair{}), eq(i, j), i != nil)
	u, v := deep{p: p, any: 5}, deep{p: q, any: 5}
	fmt.Println(u == v)
	v.rows[1][2] = 1
	fmt.Println(u == v)
	v = u
	v.any = p
	fmt.Println(u == v)
	u.any = q
	fmt.Println(u == v)
	i, j = u, v
	fmt.Println(i == j)
	i, j = [2]string{"a", "b"}, [2]string{"a", "b"}
	fmt.Println(i == j)
	i, j = [2]any{1, "x"}, [2]any{1, "x"}
	fmt.Println(i == j)
	switch i {
	case any(1):
		fmt.Println("one")
	case any([2]any{1, "x"}):
		fmt.Println("array")
	}
	switch p {
	case pair{n: 1}:
		fmt.Println("wrong")
	case q:
		fmt.Println("same")
	}
	i, j = 1, num(1)
	fmt.Println(i == j, i == 1, j == any(num(1)), j == num(1), any(struct{}{}) == any(struct{}{}))
	one, other := error(fault{1, "a"}), error(fault{1, "a"})
	fmt.Println(one == other, one == error(fault{2, "a"}), errors.Is(one, other), errors.Is(one, fault{2, "a"}))
	none, zero := math.NaN(), math.Copysign(0, -1)
	fmt.Println(any(none) == any(none), any(zero) == any(0.0), [2]float64{0, 1} == [2]float64{zero, 1}, [1]float64{none} == [1]float64{none})
	fmt.Println(spot{x: zero} == spot{on: [2]float64{0, zero}}, any(spot{x: none}) == any(spot{x: none}))
}

func keys() {
	zero := math.Copysign(0, -1)
	reals := map[float64]int{0: 1}
	reals[zero]++
	spots := map[spot]int{{}: 1}
	spots[spot{x: zero, on: [2]float64{1: zero}}]++
	fmt.Println(len(reals), reals[0], reals[zero], len(spots), spots[spot{}])
	none := math.NaN()
	odd := map[any]int{none: 1, spot{x: none}: 2, [1]float64{none}: 3}
	for range 3 {
		reals[none]++
		spots[spot{x: none}]++
		odd[none]++
		odd[spot{x: none}]++
	}
	delete(reals, none)
	_, found := reals[none]
	total := 0
	for k, v := range reals {
		if k != k {
			total += v
		}
	}
	fmt.Println(len(reals), len(spots), len(odd), found, reals[none], odd[spot{x: none}], total)
	clear(reals)
	fmt.Println(len(reals))
	m := map[any]int{1: 1, "a": 2, pair{n: 3}: 3, [2]int{1, 2}: 4, 0.0: 5, num(0): 6}
	fmt.Println(m[1], m["a"], m[pair{n: 3}], m[pair{n: 4}], m[[2]int{1, 2}], m[[2]int{2, 1}], m[zero], m[num(zero)], len(m))
	m[pair{n: 3}]++
	delete(m, [2]int{1, 2})
	_, ok := m[[2]int{1, 2}]
	fmt.Println(m[pair{n: 3}], ok, len(m))
	for k, v := range m {
		if p, ok := k.(pair); ok {
			fmt.Println(p.n, v)
		}
	}
	type key struct {
		on   any
		list [2]any
	}
	keyed := map[key]string{{on: pair{n: 1}, list: [2]any{1, fault{2, "b"}}}: "found"}
	fmt.Println(keyed[key{on: pair{n: 1}, list: [2]any{1, fault{2, "b"}}}], len(keyed[key{on: 1}]))
	// Looking for -0 first does not change the key that comes later.
	looked := map[any]int{}
	fmt.Println(looked[spot{x: zero}], looked[spot{}])
	looked[spot{}] = 1
	for k := range looked {
		fmt.Println(1/k.(spot).x > 0)
	}
	fmt.Println(unique.Make(1) == unique.Make(1), unique.Make[any](1) == unique.Make[any](1), unique.Make[any](1).Value())
	list := []int{1, 2}
	fmt.Println([0]int(list) == [0]int{}, any([0]byte([]byte("ab"))) == any([0]byte{}))
	wide, same := wider{at: [3]int{1}, any: 1}, wider{at: [3]int{1}, any: 1}
	fmt.Println(wide == same, any(wide) == any(same))
	same.z = 1
	fmt.Println(wide == same, any(wide) == any(same))
}

type wider struct {
	at                                                                                           [3]int
	any                                                                                          any
	a, b, c, d, e, f, g, h, i, j, k, l, m, n, o, p, q, r, s, t, u, v, w, x, y, z, a1, b1, c1, d1 int
}

type holder struct{ list [4]int }

func (h *holder) bump() { h.list[3]++ }

// ranges goes over arrays that the loop changes.
func ranges() {
	b := [4]byte{1, 2, 3, 4}
	for i, v := range b {
		b[3] = 100
		if i == 3 {
			fmt.Println("write", v)
		}
	}
	for i, v := range &b {
		b[3] = 9
		if i == 3 {
			fmt.Println("pointer", v)
		}
	}
	c := [3]int{1, 2, 3}
	for i, v := range c {
		c = [3]int{7, 8, 9}
		fmt.Print(i, v, " ")
	}
	d := &c
	for _, v := range *d {
		d[2] = 0
		fmt.Print(v, " ")
	}
	for _, v := range shared {
		touch()
		fmt.Print(v, " ")
	}
	h := &holder{[4]int{1, 2, 3, 4}}
	for _, v := range h.list {
		h.bump()
		fmt.Print(v, " ")
	}
	k := holder{[4]int{1, 2, 3, 4}}
	for _, v := range k.list {
		k.bump()
		fmt.Print(v, " ")
	}
	f := [2]int{1, 2}
	g := func() { f[1] = 30 }
	for _, v := range f {
		g()
		fmt.Print(v, " ")
	}
	w := [2]int{1, 2}
	r := &w[1]
	for _, v := range w {
		*r = 40
		fmt.Print(v, " ")
	}
	s := [3]int{1, 2, 3}
	for _, v := range s {
		_ = append(s[:0], 7, 7, 7)
		fmt.Print(v, " ")
	}
	t := [3]int{1, 2, 3}
	for _, v := range t {
		t[2]++
		fmt.Print(v, " ")
	}
	for _, v := range t {
		for t[2] = range 9 {
		}
		fmt.Print(v, " ")
	}
	for _, v := range t {
		for _, t[2] = range []int{4} {
		}
		fmt.Print(v, " ")
	}
	grid := [2][2]int{{1, 2}, {3, 4}}
	for _, row := range grid {
		grid[1][0] = 60
		row[1] = 5
		fmt.Print(row[0], row[1], " ")
	}
	fmt.Println(grid[0][1])
	sum := 0
	for i := range c {
		c[2] = 11
		sum += c[i]
	}
	fmt.Println(sum)
}

func main() {
	fmt.Println("# append")
	appends()
	fmt.Println("# pointers to arrays")
	pointers()
	b := []byte("abcdef")
	fmt.Println(unsafe.String(&b[1], next()), left)
	fmt.Println("# copies")
	copies()
	fmt.Println("# parallel assignment")
	swaps()
	fmt.Println("# equality")
	interfaces()
	fmt.Println("# map keys")
	keys()
	fmt.Println("# range over arrays")
	ranges()
}
