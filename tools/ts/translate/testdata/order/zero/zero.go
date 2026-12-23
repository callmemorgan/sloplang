// Package zero has nothing to run, because Go can see what this call returns.
package zero

type T struct{ Name string }

func New(name string) *T { return &T{name} }

var One = New("zero")
