// Package reflect answers simple questions about values. It can't look inside
// structs.
package reflect

import "slop"

type Kind uint

const (
	Invalid Kind = iota
	Bool
	Int
	Int8
	Int16
	Int32
	Int64
	Uint
	Uint8
	Uint16
	Uint32
	Uint64
	Uintptr
	Float32
	Float64
	Complex64
	Complex128
	Array
	Chan
	Func
	Interface
	Map
	Pointer
	Slice
	String
	Struct
	UnsafePointer
)

const Ptr = Pointer

type Type interface {
	Kind() Kind
	String() string
}

type rtype uint

func (t rtype) Kind() Kind     { return Kind(slop.GoKind(uint(t))) }
func (t rtype) String() string { return slop.NameOf(uint(t)) }

func TypeOf(x any) Type {
	if x == nil {
		return nil
	}
	return rtype(slop.TypeID(x))
}

func TypeFor[T any]() Type { return TypeOf(*new(T)) }

type Value struct{ x any }

func ValueOf(x any) Value { return Value{x} }

func (v Value) IsValid() bool  { return v.x != nil }
func (v Value) Interface() any { return v.x }
func (v Value) Type() Type     { return TypeOf(v.x) }
func (v Value) String() string { return slop.Text(v.x) }
func (v Value) Int() int64     { return int64(slop.Word(v.x)) }
func (v Value) Uint() uint64   { return uint64(slop.Word(v.x)) }
func (v Value) Float() float64 { return slop.Real(v.x) }
func (v Value) Bool() bool     { return slop.Word(v.x) != 0 }
func (v Value) Len() int       { return slop.Len(v.x) }
func (v Value) Kind() Kind {
	if v.x == nil {
		return Invalid
	}
	return TypeOf(v.x).Kind()
}

// IsNil works for slices, pointers and maps.
func (v Value) IsNil() bool {
	if v.Kind() == Slice {
		return slop.First(v.x) == 0
	}
	return slop.Word(v.x) == 0
}

func TypeAssert[T any](v Value) (T, bool) {
	x, ok := v.x.(T)
	return x, ok
}

// Index works for slices of any, strings and numbers.
func (v Value) Index(i int) Value {
	switch x := v.x.(type) {
	case []any:
		return Value{x[i]}
	case []string:
		return Value{x[i]}
	case []float64:
		return Value{x[i]}
	}
	panic("no Index for this type")
}
