// Package slop looks inside interface values.
package slop

// Kind is 1 for bool, 2 for signed and 3 for unsigned integers, 4 for floats,
// 5 for strings and 0 for the rest.
//
//slop:type_kind(x.t)
func Kind(x any) int

//slop:type_name(x.t)
func TypeName(x any) string

//slop:x.v
func Word(x any) uint

//slop:word_f64(x.v)
func Real(x any) float64

//slop:text_of(x.v)
func Text(x any) string

// Len is the length of the slice in x.
//
//slop:word_int(heap_get(self.h,x.v+1))
func Len(x any) int

// Size is the number of keys of the map in x.
//
//slop:map_size(x.v)
func Size(x any) int

// Swap exchanges two items of the slice in x.
//
//slop:swap_items(heap_get(self.h,x.v),type_width(x.t),usize(i),usize(j))
func Swap(x any, i, j int)

// Compare gives -1, 0 or 1.
//
//slop:isize(compare_bytes(a,b))-1
func Compare(a, b string) int

// First is the address of the first item of the slice in x, or 0 for nil.
//
//slop:heap_get(self.h,x.v)
func First(x any) uint

// TypeID numbers the type of x.
//
//slop:x.t
func TypeID(x any) uint

// Comparable says whether the type of x has ==.
//
//slop:type_comparable(x.t)
func Comparable(x any) bool

// Plain gives x the type that its own type stands for, such as []int for a
// type that someone declared as []int.
//
//slop:if x.t==0 then x else Any(plain_type(x.t),x.v)
func Plain(x any) any

// Zero gives a zero value of the type of x. If that's a pointer, it points to a
// new zero value.
//
//slop:zero_any(x.t)
func Zero(x any) any

// GoKind is the reflect.Kind of a type.
//
//slop:go_kind(t)
func GoKind(t uint) uint

//slop:type_name(t)
func NameOf(t uint) string

// Thrown gives the panic that a deferred function runs for, or nil. Unlike with
// recover, the panic goes on.
//
//slop:thrown()
func Thrown() any

// Borrows says whether a method that fmt calls needs the value behind a pointer.
// In Go, such a call through nil panics.
//
//slop:borrows(x.t,name)
func Borrows(x any, name string) bool

// Throw starts a panic from Thrown again. The caller has to return at once. It
// also has to call the function that panicked before, because the translator
// doesn't count Throw as a call that can panic.
//
//slop:throw_again(x)
func Throw(x any)
