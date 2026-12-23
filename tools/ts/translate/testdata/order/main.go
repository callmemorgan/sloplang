// What runs, how often and in which order, and which variable a closure keeps.
package main

import (
	"errors"
	"fmt"
	"maps"
	"math"
	"slices"
	"strings"
	"unsafe"

	_ "slop/translate/testdata/order/able"
	_ "slop/translate/testdata/order/aged"
	"slop/translate/testdata/order/alpha"
	_ "slop/translate/testdata/order/ask"
	_ "slop/translate/testdata/order/beta"
	_ "slop/translate/testdata/order/beta-2"
	. "slop/translate/testdata/order/dotted"
	_ "slop/translate/testdata/order/early"
	"slop/translate/testdata/order/notes"
	"slop/translate/testdata/order/typed"
)

var log []string

// say notes that it ran.
func say[T any](name string, x T) T {
	log = append(log, name)
	return x
}

func said(more ...any) {
	fmt.Println(strings.Join(log, " "), more)
	log = nil
}

var _ = say("first value of _", 0)
var unused = say("first value of an unused variable", 0)

var found, ok any = map[int]string{1: "one"}[say("package key", 1)]

type lookup struct{}

func (lookup) String() string { return table[1] }

// Nothing shows that hidden needs table, but plain data is there from the start.
var (
	hidden = fmt.Sprint(lookup{})
	table  = [...]string{"no", "data"}
	copied = table[1] + hidden
)

// The copies in pairs are made after changed has run.
var (
	pair    = [2]int{1, 2}
	changed = func() int { pair[1]++; return pair[1] }()
	pairs   = [2][2]int{pair, pair}
)

type second struct{}

func (second) String() string { return fmt.Sprint(later) }

// After a call, Go no longer copies a variable before the program starts.
var (
	begun = fmt.Sprint(second{})
	five  = 5
	later = five
)

type none struct{}

type hollow struct {
	a none
	b [0]int
}

type inner struct {
	a, b int
	list [2]int
}

type middle struct {
	inner
	c int
}

type outer struct {
	middle
	d int
}

func operands() {
	var x, y = say("x", 1), [2]int{say("y", 2), 0}
	said(x, y[0])
	m := map[int][2]int{}
	m[say("key", 1)] = [2]int{say("value", 2), 0}
	say("map", m)[say("key", 2)] = [2]int{say("value", 3), 0}
	said(m[1][0], m[2][0])
	c := make(chan int, 1)
	say("channel", c) <- say("sent", 5)
	c2 := make(chan [2]int, 1)
	say("channel", c2) <- [2]int{say("sent", 6), 0}
	said(<-c, (<-c2)[0])
	delete(say("map", m), say("key", 1))
	delete(say("map", m), [1]int{say("key", 1)}[0])
	clear(say("map", m))
	said(len(m))
	list := [2]int{1, 2}
	fmt.Println(len(say("array", list)), cap(say("pointer", &list)), len(list))
	for i := range say("array", list) {
		say("round", i)
	}
	for range say("pointer", &list) {
		say("round", 0)
	}
	said()
	rows := []struct{ list [2]int }{{list}}
	_ = rows[say("index", 0)].list
	for i := range rows[say("index", 0)].list {
		say("round", i)
	}
	fmt.Println(len(rows[say("index", 0)].list), rows[0].list[1])
	said()
	_, _ = any(say("empty", none{})), [2]none{say("first", none{}), say("second", none{})}
	_, _ = []none{say("item", none{})}, hollow{a: say("a", none{}), b: say("b", [0]int{})}
	_, _ = &hollow{a: say("a", none{})}, [][0]int{6: say("seven", [0]int{})}
	_ = say("items", []int{1, 2})[say("index", 1)]
	at := &none{}
	_, *say("to", at) = *say("from", at), say("value", none{})
	_, _ = map[string]hollow{}[say("key", "a")].a, map[string]hollow{"b": {}}[say("key", "b")].b
	said(len(append([]none{}, say("added", none{}))))
	for i, v := range say("nothing", [2]none{}) {
		say("round", i)
		at = &v
	}
	switch v := say("nothing", [2]none{})[say("index", 1)]; say("tag", v) {
	case say("nothing", [2]none{})[0]:
		say("same", at)
	}
	said()
	switch {
	case say("one", true), say("two", true):
		said("first")
	}
	switch yes := any(true); {
	case any(1), say("holds", yes):
		said("interface")
	}
	switch [1]int{say("tag", 2)} {
	case [1]int{say("one", 1)}, [1]int{say("two", 2)}, [1]int{say("three", 3)}:
		said("list")
	case [1]int{say("four", 4)}:
	}
	if say("left", true) || [1]int{say("right", 1)} == [1]int{1} {
		said("or")
	}
	fmt.Println(say("first", 1), say("left", true) && say("right", 2) == [2]int{say("item", 2), 0}[0])
	said()
	o := outer{a: say("a", 1), d: say("d", 2), b: say("b", 3), c: say("c", 4), list: say("list", list)}
	p := &outer{d: say("d", 5), list: list, a: say("a", 6)}
	list[0] = 9
	said(o.a, o.b, o.c, o.d, o.list[0], p.a, p.b, p.d, p.list[0])
	func() {
		defer delete(say("map", m), say("key", 1))
		defer clear(say("map", m))
		m[1] = [2]int{}
		say("body", 0)
	}()
	said(len(m))
}

func places() {
	a, m := [2]int{1, 2}, map[[2]int]int{}
	a, m[a] = [2]int{3, 4}, 5
	fmt.Println(m[[2]int{1, 2}], m[a], a[0])
	i, list := 2, []int{0, 0, 0}
	for i, list[i] = range []int{7, 8} {
	}
	fmt.Println(i, list)
	var to struct {
		k int
		v float64
	}
	for to.k, to.v = range maps.All(map[int]float64{3: 4}) {
	}
	for i, list[i] = range slices.All([]int{5, 6}) {
	}
	fmt.Println(to.k, to.v, i, list)
	for list[1], i = range list {
		fmt.Print(i, " ")
	}
	for list[0], i = range slices.Backward(list) {
		fmt.Print(i, " ")
	}
	fmt.Println(list)
}

func swapped() (a, b [2]int) {
	defer func() { a[1] = 7 }()
	a[0], b[0] = 1, 2
	return b, a
}

var (
	kept  func() (int, [2]int)
	whole *[2]int
)

// keeps leaves its results where something can read them later.
func keeps() (n int, a [2]int) {
	kept = func() (int, [2]int) { return n, a }
	whole = &a
	return 5, [2]int{6, 7}
}

type marked struct{ kind typed.T }

func deferred() {
	for i := range 3 {
		defer fmt.Println("deferred", i)
	}
	for i := 0; i < 2; i++ {
		defer func(list ...int) { fmt.Println("list", len(list), list[0]) }(i, 9)
	}
	defer func() (int, string) { fmt.Println("deferred with results"); return 1, "" }()
}

func upTo(n int) func(func(int) bool) {
	return func(yield func(int) bool) {
		for i := range n {
			if !yield(i) {
				return
			}
		}
	}
}

type stack struct{ items []int }

// taken takes items off while a loop goes over them.
func (s *stack) taken(yield func(int) bool) {
	for len(s.items) > 0 {
		last := s.items[len(s.items)-1]
		s.items = s.items[:len(s.items)-1]
		if !yield(last) {
			return
		}
	}
}

// overValues loops over functions that aren't the result of a call.
func overValues() {
	s, n := stack{[]int{1, 2, 3, 4}}, 0
	for x := range s.taken {
		if fmt.Print(x, " "); x == 3 {
			break
		}
	}
	for x := range s.taken {
		fmt.Print(x, " ")
	}
	for x := range func(yield func(int) bool) { n++; yield(n); n++ } {
		n += 10 * x
	}
	seq := upTo(1)
	show := func() {
		for x := range seq {
			fmt.Print(x, " ")
		}
	}
	seq = upTo(3)
	show()
	fmt.Println(len(s.items), n)
}

func early(stop int) (n int, why string) {
	defer func() { n, why = n*10, why+"!" }()
	for i := range upTo(5) {
		defer func() { why += fmt.Sprint(i) }()
		if i == 1 && stop == 1 {
			return i, "value"
		}
		n, why = i, "bare"
		if i == stop {
			return
		}
	}
	return n, "end"
}

func labels() {
outer:
	for x := range upTo(4) {
		for y := range upTo(3) {
			for z := range 3 {
				switch {
				case z == 1:
					continue
				case y == 1 && x == 0:
					continue outer
				case x == 2:
					break outer
				}
				fmt.Print(x, y, z, " ")
			}
		}
	}
again:
	for x := range 3 {
		if x == 0 {
			leave := "leave"
			fmt.Print(leave, " ")
		}
		for y := range 2 {
			if x == y {
				continue again
			}
			fmt.Print(x, y, " ")
		}
	}
	fmt.Println()
}

func closures() {
	var all []func() int
	for i := 0; func() bool { all = append(all, func() int { i += 10; return i }); return i < 3 }(); i++ {
		all = append(all, func() int { i++; return i })
	}
	for i := 0; i < 3; i, all = i+1, append(all, func() int { i *= 2; return i }) {
		all = append(all, func() int { return i })
	}
	for i := 0; i < 6; i++ {
		if i%2 == 0 {
			i++
			continue
		}
		p := &i
		all = append(all, func() int { *p += 100; return i })
	}
	for _, f := range all {
		fmt.Print(f(), " ")
	}
	fmt.Println()
	var ends []*int
	for i := 0; i < 3; i++ {
		ends = append(ends, &i)
	}
	fmt.Println(*ends[0], *ends[1], *ends[2])
	f, g := unread(4), unread(5)
	fmt.Println(f(), g())
}

const debug = false

func raise(p *int) { *p++ }

// unread takes an address in code that Go leaves out.
func unread(n int) func() int {
	if debug {
		raise(&n)
	}
	return func() int { return n }
}

// The translation has names of its own for some of these.
func mul(result_, frame int) int {
	var self [2]int
	env := &self
	env[0] = result_ * frame
	return self[0]
}

func rem(held [2]int) (result_ int) {
	for _, v := range held {
		held[1] = 50
		result_ += v
	}
	return
}

func change(unused [2]int) int {
	unused[0] = 5
	return unused[0]
}

// It also joins the names of types.
type (
	A        struct{ x float64 }
	A_B      struct{ x int }
	B_C      struct{ y bool }
	C        struct{ y string }
	A_to_int struct{ x string }
)

func pairOf() (A_B, C)                { return A_B{1}, C{"c"} }
func otherPair() (A, B_C)             { return A{1.5}, B_C{true} }
func takes(f func(A_to_int))          { f(A_to_int{"to"}) }
func turns(f func(A) int) (n float64) { return float64(f(A{2})) }

func joined() {
	a, b := pairOf()
	c, d := otherPair()
	takes(func(e A_to_int) { fmt.Println(a.x, b.y, c.x, d.y, e.x, turns(func(a A) int { return int(a.x) + 1 })) })
}

// local has a type of its own for each T.
func local[T comparable](x T) (any, string) {
	type item struct {
		x    T
		next *item
	}
	var v any = item{x, &item{x: x}}
	_, ok := v.(item)
	return v, fmt.Sprint(v.(item).next.x, ok, v == any(item{x: x}))
}

type set[T comparable] struct{ m map[T]int }

func (s set[T]) sorted(less func(a, b T) int) (out []T) {
	type entry struct {
		key T
		n   int
	}
	var list []entry
	for k, n := range s.m {
		list = append(list, entry{k, n})
	}
	slices.SortFunc(list, func(a, b entry) int { return less(a.key, b.key) })
	for _, e := range list {
		for range e.n {
			out = append(out, e.key)
		}
	}
	return
}

func kind(x any) string {
	switch x.(type) {
	case nil:
		return "nil"
	case uint8:
		return "uint8"
	case rune:
		return "rune"
	case []uint8:
		return "bytes"
	case map[rune]byte:
		return "map"
	case <-chan int:
		return "from"
	case chan<- int:
		return "to"
	case chan int:
		return "both"
	case struct {
		N int `json:"n"`
	}:
		return "tagged"
	case struct{ N int }:
		return "plain"
	}
	return "other"
}

func kinds() {
	c := make(chan int)
	fmt.Println(kind(byte(1)), kind('a'), kind([]byte{}), kind(map[int32]uint8{}), kind((<-chan int)(c)), kind((chan<- int)(c)), kind(c))
	fmt.Println(kind(struct {
		N int `json:"n"`
	}{1}), kind(struct{ N int }{1}), kind(struct{ N int8 }{1}), any(byte(1)) == any(uint8(1)))
	a, s := local(1)
	b, t := local("x")
	for _, x := range []any{[]byte{}, 'a', []any{}, struct{}{}, struct {
		N    int `json:"n"`
		text string
		none
	}{}, func(a, b int, more ...string) (n int, err error) { return }, func(string) {}, a, b, set[string]{}, &set[[2]notes.Kind]{},
		map[rune][2]any{}, make(chan (<-chan int)), make(chan<- chan int), new(interface{ stringer }), new(interface {
			error
			close()
		}), unsafe.Pointer(nil), notes.Kind(1)} {
		fmt.Printf("%T\n", x)
	}
	d, _ := local(1)
	fmt.Println(s, t, a == b, a == any(d), set[string]{map[string]int{"b": 1, "a": 2}}.sorted(strings.Compare), set[int]{map[int]int{3: 1, 2: 2}}.sorted(func(a, b int) int { return a - b }))
	type plain struct{ N int }
	var anon struct{ N int } = plain{4}
	var named plain = anon
	list := []struct{ N int }{named, anon, plain{5}}
	fmt.Println(anon == named, list[2].N, func(p plain) int { return p.N }(list[1]))
}

type stringer interface{ String() string }

type arr [2]int

func (a arr) sum() int   { return a[0] + a[1] }
func (a *arr) add(n int) { a[0] += n }

type holder struct {
	*arr
	n int
}

// address points at a variable that each case of a switch has for itself.
func address(x any) *int {
	switch v := x.(type) {
	case *int, bool:
		return nil
	case
		int:
		return &v
	}
	return nil
}

// renamed has a line that says it comes from another file.
func renamed(n int) *int {
//line other.go:1
	m := n * 3
	return &m
}

func methods() {
	a := arr{1, 2}
	sum, add, far := (*arr).sum, (*arr).add, holder.sum
	add(&a, 5)
	fmt.Println(sum(&a), far(holder{&a, 1}), arr.sum(a))
	p, q := address(1), address(2)
	_, twice := "Go's compiler gives no column for a variable this far to the right..............................................................................................................................................................................................", func(n int) *int { m := n * 2; return &m }
	r, s := twice(1), twice(2)
	fmt.Println(*p, *q, *r, *s)
	t, one := notes.Kept[string]("t")
	u, other := notes.Kept[string]("u")
	*one = -1
	fmt.Println(*t, *u, *one, *other > 0)
	go rem([2]int{1, 2}) // Nobody takes the result.
	v, w := renamed(1), renamed(2)
	fmt.Println(*v, *w)
	var empty struct{ a, b struct{} }
	empty.a = say("empty", struct{}{})
	said(empty == struct{ a, b struct{} }{})
}

type lists []int

func (l lists) Error() string        { return fmt.Sprint([]int(l)) }
func (l lists) Is(target error) bool { return target == errors.ErrUnsupported }

type code int

func (c code) Error() string { return "code" }
func (c code) As(to any) bool {
	l, ok := to.(*lists)
	if ok {
		*l = make(lists, c)
	}
	return ok
}

// relay passes As on with a target of any type.
type relay struct{ error }

func (r relay) As(to any) bool { return errors.As(r.error, to) }

func failures() {
	base, other := errors.New("base"), errors.New("other")
	odd := error(lists{1})
	both := errors.Join(nil, base, fmt.Errorf("deep: %w", odd))
	fmt.Println(errors.Is(odd, odd), errors.Is(odd, base), errors.Is(nil, nil), errors.Is(odd, nil), errors.Is(nil, odd))
	fmt.Println(errors.Is(both, base), errors.Is(both, other), errors.Is(both, errors.ErrUnsupported), errors.Unwrap(both) == nil)
	one, two := fmt.Errorf("say %v", base), fmt.Errorf("%w, %d and %w", base, 5, other)
	fmt.Println(one, two, errors.Is(one, base), errors.Is(two, base), errors.Is(two, other), errors.Unwrap(two))
	fmt.Printf("%T %T %T %T\n", one, two, both, fmt.Errorf("%w", base))
	found, ok := errors.AsType[lists](both)
	fmt.Println(len(found), ok)
	found, ok = errors.AsType[lists](code(4))
	fmt.Println(len(found), ok)
	var c code
	fmt.Println(errors.As(errors.Join(base, fmt.Errorf("%w", code(3))), &c), int(c), errors.As(both, &c), errors.As(nil, &c), int(c))
	var is interface{ Is(error) bool }
	fmt.Println(errors.As(both, &is), is.(lists)[0], errors.As(base, &is))
	as, in := errors.As, struct{ before, c, after code }{}
	fmt.Println(as(relay{errors.Join(base, code(6))}, &in.c), int(in.before), int(in.c), int(in.after), as(relay{code(5)}, &found), len(found))
	var r relay
	fmt.Println(as(struct{ error }{base}, &r), r.error == base)
}

func printed() {
	n, minus := len(log), int8(-128)
	defer println("deferred", n)
	println(say("number", 1), n > 0, "text", 1.5, 1e21, minus, uint64(math.MaxUint64), math.Inf(-1), 'x', float32(n+1)/3)
	print(n, " and ", n, "\n")
	n++
	println()
}

func numbers() {
	least, small, minus := math.MinInt, int8(-128), -1
	fmt.Println(least/minus, least%minus, small/int8(minus), small%int8(minus), least/-1, least/2, 7/minus)
	small /= int8(minus)
	n, one, far := -7, int8(-5), 70
	fmt.Println(small, n>>64, one>>8, one>>7, n>>far, one>>far, n<<far, uint8(200)>>8, say("shifted", 5)<<70>>1)
	said()
	n <<= 2.0
	fmt.Println(n, n>>1.0, [...]int{4, 5, 6}[2.0], len(make([]int, 1e1)))
	short := uint16(len(log) + 3)
	fmt.Println(-(short << 16), ^(short << 16), short<<16+short, short-short<<16, ^(one << 8), -(one << 8))
	odd := []uint64{65, 1<<32 + 65, math.MaxUint64, 0x10ffff + 1, 0xd800}
	for _, x := range odd {
		fmt.Printf("%q %q %q ", string(rune(x)), string(x), string(int64(x)))
	}
	fmt.Println(string(uint32(1<<31)) == string(int8(-1)))
}

func reals() {
	half := -0.5 * float64(len(log)+1)
	fmt.Println(uint64(half), uint(half/2), uint8(half), int32(half*4), uint64(-half*1e19), uint32(-half*8e9))
	nan, zero, minus := math.NaN(), 0.0, math.Copysign(0, -1)
	sign := func(x float64) string { return fmt.Sprint(1/x > 0) }
	fmt.Println(min(1, nan) != min(1, nan), min(nan, 1) != min(nan, 1), max(nan, 1) != max(nan, 1), max(1, nan) != max(1, nan))
	fmt.Println(sign(min(zero, minus)), sign(min(minus, zero)), sign(max(zero, minus)), sign(max(minus, zero)), min(2.5, zero, -1), max(zero, 2.5, 1))
}

func loops() {
	m := map[string]int{"A": 1, "b": 2, "C": 3}
	for k, v := range m {
		delete(m, k)
		m[strings.ToLower(k)] = v
	}
	n := map[int]bool{0: true}
	rounds := 0
	for k := range n {
		n[k+1] = true
		rounds++
	}
	fmt.Println(m["a"], m["b"], m["c"], len(m), rounds > 0, len(n) == rounds+1 || len(n) == rounds)
	for i := range uint64(math.MaxUint64) {
		if i == 2 {
			fmt.Println("stopped at", i)
			break
		}
	}
	for i := range int8(-3) {
		fmt.Println("never", i)
	}
	type half struct {
		a int
		_ int
	}
	x, y := half{1, 2}, half{1, 3}
	fmt.Println(x == y, any(x) == any(y), map[half]int{x: 5}[y])
}

func main() {
	fmt.Println("# packages")
	fmt.Printf("%q %d %v %v\n", notes.List, alpha.N, found, ok == true)
	fmt.Println(hidden, copied, pairs[1][1], changed, begun, later, marked{}.kind, Dots)
	fmt.Println("# order of calls")
	said()
	operands()
	places()
	fmt.Println("# named results")
	a, b := swapped()
	fmt.Println(a[0], a[1], b[0], b[1])
	for _, stop := range []int{0, 1, 2, 9} {
		fmt.Println(early(stop))
	}
	x, y := keeps()
	n, again := kept()
	fmt.Println(x, y[0], n, again[0], again[1], whole[1])
	fmt.Println("# loops")
	deferred()
	fmt.Println(shared(), "in a file for Go 1.21")
	labels()
	overValues()
	closures()
	loops()
	fmt.Println("# names")
	list := [2]int{1, 2}
	fmt.Println(mul(6, 7), rem(list), change(list), list[0])
	joined()
	fmt.Println("# types in interfaces")
	kinds()
	fmt.Println("# methods and addresses")
	methods()
	fmt.Println("# errors")
	failures()
	fmt.Println("# numbers")
	printed()
	numbers()
	reals()
}
