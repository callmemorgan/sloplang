// Exercises panics that a recover catches by type, forward gotos and channels.
package main

import (
	"errors"
	"fmt"
	"slices"
	"strings"
	"sync"
)

type giveUp struct{ at int }
type other struct{ why string }

type parser struct {
	text  string
	pos   int
	notes []string
}

func (p *parser) note(s string) { p.notes = append(p.notes, s) }

func (p *parser) next() byte {
	if p.pos == len(p.text) {
		panic(giveUp{p.pos})
	}
	p.pos++
	return p.text[p.pos-1]
}

// value reads (…), which can be nested, or one character.
func (p *parser) value() (depth int, s string) {
	defer func() { p.note(fmt.Sprint("left ", depth, s)) }()
	c := p.next()
	if c != '(' {
		if c == '!' {
			panic(&other{"bang"})
		}
		return 0, string(c)
	}
	for {
		d, t := p.value()
		if t == ")" {
			return depth + 1, "<" + s + ">"
		}
		depth, s = max(d, depth), s+t
	}
}

func try(text string) (out string, err error) {
	p := &parser{text: text}
	defer func() { out += "|" + strings.Join(p.notes, ",") }()
	defer func() {
		r := recover()
		if g, ok := r.(giveUp); ok {
			err = fmt.Errorf("gave up at %d", g.at)
		} else if o, ok := r.(*other); ok {
			err = errors.New(o.why)
		} else if r != nil {
			panic(r)
		}
	}()
	d, s := p.value()
	return fmt.Sprint(d, s), nil
}

// inside catches one value and throws another, which its caller catches.
func inside(n int) (s string) {
	defer func() {
		if g, ok := recover().(giveUp); ok {
			s = fmt.Sprint("outer ", g.at)
		}
	}()
	func() {
		defer func() {
			if o, ok := recover().(*other); ok {
				panic(giveUp{len(o.why) + n})
			}
		}()
		if n > 0 {
			panic(&other{"four"})
		}
		s = "calm"
	}()
	return s + "!"
}

type limit int
type name string
type note struct{ s string }

// asks names several types in a switch.
func asks(x any) (s string) {
	defer func() {
		switch e := recover().(type) {
		case nil:
			s += " and calm"
		case giveUp:
			s = fmt.Sprint("at ", e.at)
		case *other, limit:
			s = fmt.Sprintf("a %T", e)
		default:
			s = "something else"
		}
	}()
	switch x := x.(type) {
	case giveUp:
		panic(x)
	case *other:
		panic(x)
	case limit:
		panic(x)
	case name:
		panic(x)
	case note:
		panic(x)
	}
	return "quiet"
}

// holds keeps what it caught in variables first.
func holds(x any) (s string) {
	defer func() {
		var r, more = recover(), 1
		if n, ok := r.(name); ok {
			s = fmt.Sprint(n, more)
		}
	}()
	defer func() {
		var r any
		r = recover()
		switch r := r.(type) {
		case note:
			panic(name(r.s + "!"))
		case nil:
			s = "nothing"
		}
	}()
	return asks(x)[:1] + throws(x)
}

func throws(x any) string {
	if n, ok := x.(note); ok {
		panic(n)
	}
	return "."
}

func risky(n int) int {
	if n < 0 {
		panic(giveUp{n})
	}
	return n
}

// early makes a call before its recover is in place.
func early(n int) (s string) {
	x := risky(n)
	defer func() {
		if g, ok := recover().(giveUp); ok {
			s = fmt.Sprint("early caught ", g.at)
		}
	}()
	risky(n - 5)
	return fmt.Sprint("early ", x)
}

// maybe doesn't always recover.
func maybe(n int, catch bool) (s string) {
	defer func() {
		if !catch {
			return
		}
		if g, ok := recover().(giveUp); ok {
			s = fmt.Sprint("maybe caught ", g.at)
		}
	}()
	defer func() { _ = catch && recover() != nil }()
	risky(n)
	return "maybe"
}

// again throws something of its own.
func again(n int) string {
	defer func() {
		if g, ok := recover().(giveUp); ok {
			panic(giveUp{g.at * 2})
		}
	}()
	risky(n)
	return "again"
}

func watch(f func() string) {
	defer func() {
		if g, ok := recover().(giveUp); ok {
			fmt.Println("thrown", g.at)
		}
	}()
	s := f()
	fmt.Println("gave", s)
}

type reader interface{ read(int) int }
type fine struct{}
type broken struct{}

func (fine) read(n int) int   { return n * 2 }
func (broken) read(n int) int { panic(giveUp{n}) }

func each(xs []int, f func(int) int) (sum int) {
	for _, x := range xs {
		sum += f(x)
	}
	return sum
}

// through throws from a method behind an interface, inside a callback.
func through(r reader) (n int) {
	defer func() {
		if g, ok := recover().(giveUp); ok {
			n = -g.at
		}
	}()
	return 1 + each([]int{4, 5}, func(x int) int { return r.read(x) + 1 })
}

type (
	numbers = []int
	stopper interface{ stop(int8) int }
	quitter interface {
		stopper
		name() string
	}
	quit           struct{}
	job            struct{ quit } // stop comes from quit
	box[T any]     struct{ x T }
	checker        interface{ check(int16) int }
	visitor[T any] interface{ visit(T) int }
	guest          struct{}
)

func (quit) stop(n int8) int             { return risky(int(-n)) }
func (job) name() string                 { return "job" }
func (b *box[T]) check(x T) int          { return risky(-1) }
func (guest) visit(n int32) int          { return risky(int(-n)) }
func fail[T any](x T) int                { return risky(-1) }
func visit[T any](v visitor[T], x T) int { return past(v.visit(x)) }

var passed int

// past notes that the code after a panic ran.
func past(n int) int { passed++; return n }

// ways lists calls that reach risky without naming it.
var ways = []func() int{
	func() int { return past(quitter(job{}).stop(1)) },
	func() int {
		return func(f func(any) int) int { return past(f(1)) }(func(x interface{}) int { return risky(-1) })
	},
	func() int {
		return func(f func(uint8) int) int { return past(f(1)) }(func(x byte) int { return risky(-1) })
	},
	func() int {
		return func(f func(func(int) bool) int) int { return past(f(nil)) }(func(yes func(n int) bool) int { return risky(-1) })
	},
	func() int {
		return func(f func([]int) int) int { return past(f(nil)) }(func(numbers) int { return risky(-1) })
	},
	func() int { return func(f func(int8) int) int { return past(f(1)) }(quitter(job{}).stop) },
	func() int { return func(f func(quit, int8) int) int { return past(f(quit{}, 1)) }(quit.stop) },
	func() int { return func(f func(string) int) int { return past(f("")) }(fail[string]) },
	func() int { return func(f func(int16) int) int { return past(f(1)) }((&box[int16]{}).check) },
	func() int { return past(checker(&box[int16]{}).check(1)) },
	func() int { return visit(guest{}, int32(1)) },
}

// list goes over some numbers and notes when it stops early.
func list(notes *[]string, xs ...int) func(func(int, int) bool) {
	return func(yield func(int, int) bool) {
		defer func() { *notes = append(*notes, "list ends") }()
		for i, x := range xs {
			if !yield(i, x) {
				*notes = append(*notes, "no more")
				return
			}
		}
	}
}

// around throws from the body of a loop over a function.
func around(r reader, stop int) (out string) {
	var notes []string
	defer func() {
		if g, ok := recover().(giveUp); ok {
			out += fmt.Sprint(" gave up at ", g.at)
		}
		out += fmt.Sprint(" ", notes)
	}()
	for i, x := range list(&notes, 7, 8, 9) {
		defer func() { notes = append(notes, fmt.Sprint("round ", i)) }()
		for _, y := range list(&notes, x, 1) {
			if i*10+y == stop {
				panic(giveUp{stop})
			}
			out += fmt.Sprint(r.read(y), " ")
		}
	}
	for x := range slices.Values([]int{5}) {
		if stop == x {
			panic(giveUp{-1})
		}
	}
	return out + "done"
}

func jumps(n int) string {
	s := "a"
	if n == 1 {
		goto done
	}
	for i := 0; ; i++ {
		if i == n {
			goto late
		}
		s += "b"
	}
late:
	s += "c"
done:
	return s + "d"
}

func channels() {
	c := make(chan string, 4)
	done := make(chan int)
	go func() {
		for i := 0; i < 3; i++ {
			c <- fmt.Sprint("item ", i)
		}
		done <- 7
		close(c)
	}()
	fmt.Println(<-done, <-c, <-c, <-c, <-c == "")
}

func main() {
	for _, s := range []string{"x", "(ab(c)d)", "(ab", "((a)!)", ""} {
		out, err := try(s)
		fmt.Printf("%q %s %v\n", s, out, err)
	}
	fmt.Println(inside(0), inside(3))
	for _, x := range []any{nil, giveUp{3}, &other{}, limit(4), name("n"), note{"m"}} {
		fmt.Println(asks(x), holds(x))
	}
	for _, n := range []int{9, 2, -1} {
		watch(func() string { return early(n) })
		watch(func() string { return maybe(n, false) })
		watch(func() string { return maybe(n, true) })
		watch(func() string { return again(n) })
	}
	fmt.Println(through(fine{}), through(broken{}), through(&fine{}))
	fmt.Println(around(fine{}, 0), around(broken{}, 0), around(fine{}, 11), around(fine{}, 28), around(fine{}, 5))
	for _, f := range append(ways, forms...) {
		watch(func() string { return fmt.Sprint(f()) })
	}
	fmt.Println(passed, "went on")
	fmt.Println(hinted(0), hinted(1), signals(0), signals(5))
	fmt.Println(collect(func(fail func(string)) int { fail("too long"); return 1 }))
	fmt.Println(collect(func(func(string)) float64 { return 2.5 }))
	fmt.Println(gather([]string{"a", "b"}, false), gather([]int{1, 2, 3}, true))
	fmt.Printf("%v|%5s|%d|%s\n", touchy(-1), touchy(-2), touchy(-3), touchy(4))
	fmt.Println(find(func(found func(string)) { found("here") }))
	fmt.Println(find(func(func(int)) { finish(12) }))
	fmt.Println(find(func(func(bool)) {}))
	fmt.Println(first[int, tooBig]([]int{1, 20}, func(n int) {
		if n > 9 {
			panic(tooBig{n})
		}
	}))
	runs := 0
	load := sync.OnceValue(func() int { runs++; return risky(runs - 7) })
	start := sync.OnceFunc(func() { runs++; risky(-runs) })
	for range 2 {
		watch(func() string { return fmt.Sprint("loaded ", load()) })
		watch(func() string { start(); return "started" })
	}
	fmt.Println(runs, "runs")
	fmt.Println(jumps(0), jumps(1), jumps(3))
	channels()
}
