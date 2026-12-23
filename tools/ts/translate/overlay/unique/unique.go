// Package unique for a program with one thread.
package unique

type Handle[T comparable] struct{ value *T }

func (h Handle[T]) Value() T { return *h.value }

// The same value can come as an int and as an any.
type key struct{ value, kind any }

var made = map[key]any{}

func Make[T comparable](value T) Handle[T] {
	k := key{value, (*T)(nil)}
	if p, ok := made[k]; ok {
		return Handle[T]{p.(*T)}
	}
	p := &value
	made[k] = p
	return Handle[T]{p}
}
