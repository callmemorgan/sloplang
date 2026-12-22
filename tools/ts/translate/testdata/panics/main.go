// Exercises panics that a recover catches by type, forward gotos and channels.
package main

import (
	"errors"
	"fmt"
	"strings"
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
	fmt.Println(through(fine{}), through(broken{}), through(&fine{}))
	fmt.Println(jumps(0), jumps(1), jumps(3))
	channels()
}
