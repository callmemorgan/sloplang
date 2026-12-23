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

// collect and find have their own types to stop with.
func collect[T any](f func(fail func(string)) T) (v T, why string) {
	type bail struct{ why string }
	defer func() {
		if b, ok := recover().(bail); ok {
			why = b.why
		}
	}()
	return f(func(why string) { panic(bail{why}) }), ""
}

// gather stops with a list or a map of a type of its own.
func gather[T any](list []T, named bool) (n int) {
	type item struct{ value T }
	defer func() {
		switch r := recover().(type) {
		case []item:
			n = len(r)
		case map[string]item:
			n = -len(r)
		}
	}()
	if named {
		panic(map[string]item{"first": {list[0]}})
	}
	var items []item
	for _, v := range list {
		items = append(items, item{v})
	}
	panic(items)
}

// A touchy number has no text if it's negative.
type touchy int

func (t touchy) String() string {
	if t < 0 {
		panic(hint("no text"))
	}
	return "text"
}

type result[T any] struct{ value T }

func find[T any](f func(found func(T))) (v T, ok bool) {
	defer func() {
		if r, is := recover().(*result[T]); is {
			v, ok = r.value, true
		}
	}()
	f(func(v T) { panic(&result[T]{v}) })
	return
}

func finish[T any](v T) { panic(&result[T]{v}) }

// first passes the type that catch asks for on to it.
func first[T, E any](list []T, f func(T)) (s string) {
	for _, x := range list {
		func() {
			defer catch[E](&s)
			f(x)
		}()
	}
	return s
}

type tooBig struct{ n int }

func signals(n int) (s string) {
	if n == 0 {
		defer catch[signal](&s)
		panic(signal{4})
	}
	defer catch[alarm](&s)
	toss(alarm{n})
	return "quiet"
}
