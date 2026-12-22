// Package unique for a program with one thread.
package unique

type Handle[T comparable] struct{ value *T }

func (h Handle[T]) Value() T { return *h.value }

var made = map[any]any{}

func Make[T comparable](value T) Handle[T] {
	if p, ok := made[value]; ok {
		return Handle[T]{p.(*T)}
	}
	p := &value
	made[value] = p
	return Handle[T]{p}
}
