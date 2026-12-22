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
//slop:word_int(word_get(self.h,x.v+1))
func Len(x any) int

// Swap exchanges two items of the slice in x.
//
//slop:swap_items(word_get(self.h,x.v),type_width(x.t),usize(i),usize(j))
func Swap(x any, i, j int)

// Compare gives -1, 0 or 1.
//
//slop:isize(compare_bytes(a,b))-1
func Compare(a, b string) int

// First is the address of the first item of the slice in x, or 0 for nil.
//
//slop:word_get(self.h,x.v)
func First(x any) uint

// TypeID numbers the type of x.
//
//slop:x.t
func TypeID(x any) uint

// GoKind is the reflect.Kind of a type.
//
//slop:go_kind(t)
func GoKind(t uint) uint

//slop:type_name(t)
func NameOf(t uint) string
