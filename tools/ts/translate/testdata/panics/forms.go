package main

import "fmt"

// Less usual ways to reach a panic and to ask for its type.

type (
	coded interface {
		~int
		code() int
	}
	color  int
	action func(int8) int
	sized  interface{ size() int }
	sizer  interface {
		sized
		name() string
	}
	loud  struct{}
	blank struct{}
	named struct{ sized } // size comes from an interface
)

func (c color) code() int  { return risky(-int(c)) }
func (loud) size() int     { return risky(-1) }
func (blank) name() string { return "blank" }
func (named) name() string { return "named" }

// pair names the types that its result gets its methods from.
func pair() (both struct {
	loud
	blank
}) {
	return
}

func code[T coded](x T) int                   { return past(x.code()) }
func apply[F ~func(int8) int](f F) int        { return past(f(1)) }
func pick[F interface{ action }](fs ...F) int { return past(fs[0](1)) }
func toss[E any](e E) int                     { panic(e) }
func sum[S ~func(func(int) bool)](xs S) (n int) {
	for x := range xs {
		n += x
	}
	return past(n)
}

// forms belongs to ways.
var forms = []func() int{
	func() int { return past(sizer(named{loud{}}).size()) },
	func() int { return past(sizer(&named{&named{loud{}}}).size()) },
	func() int { return past(sizer(pair()).size()) },
	func() int { return past(sizer.size(named{loud{}})) },
	func() int { return code(color(1)) },
	func() int { return apply(action(job{}.stop)) },
	func() int { return apply(func(int8) int { return risky(-1) }) },
	func() int { return pick(action(quit{}.stop)) },
	func() int { return sum(func(yield func(int) bool) { yield(risky(-1)) }) },
	func() int { return past(toss(giveUp{-1})) },
}

type (
	hint   string
	signal struct{ n int }
	alarm  struct{ n int }
)

// hinted keeps the value in the first part of the switch.
func hinted(n int) (s string) {
	defer func() {
		switch r := recover(); r.(type) {
		case hint:
			s = "a hint"
		}
	}()
	if n > 0 {
		panic(hint("psst"))
	}
	return "no hint"
}

// catch asks for the type that its caller gives.
func catch[E any](s *string) {
	if e, ok := recover().(E); ok {
		*s = fmt.Sprintf("caught %T", e)
	}
}

func signals(n int) (s string) {
	if n == 0 {
		defer catch[signal](&s)
		panic(signal{4})
	}
	defer catch[alarm](&s)
	toss(alarm{n})
	return "quiet"
}
