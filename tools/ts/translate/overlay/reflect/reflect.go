// Package reflect answers simple questions about values. It can't look inside
// structs.
package reflect

import (
	"slop"
	"strconv"
	"unsafe"
)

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

var kindNames = []string{"invalid", "bool", "int", "int8", "int16", "int32", "int64", "uint", "uint8", "uint16", "uint32", "uint64", "uintptr",
	"float32", "float64", "complex64", "complex128", "array", "chan", "func", "interface", "map", "ptr", "slice", "string", "struct", "unsafe.Pointer"}

func (k Kind) String() string {
	if uint(k) < uint(len(kindNames)) {
		return kindNames[k]
	}
	return "kind" + strconv.Itoa(int(k))
}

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

func TypeFor[T any]() Type {
	if t := TypeOf(*new(T)); t != nil {
		return t
	}
	return face(slop.TypeID([]T(nil)))
}

// face is an interface type. No value in an any has one, so this keeps the
// number of the type of a slice of them.
type face uint

func (t face) Kind() Kind     { return Interface }
func (t face) String() string { return slop.NameOf(uint(t))[2:] }

type Value struct{ x any }

func ValueOf(x any) Value { return Value{x} }

func (v Value) IsValid() bool  { return v.x != nil }
func (v Value) Interface() any { return v.x }
func (v Value) Type() Type     { return TypeOf(v.x) }
func (v Value) Int() int64     { return int64(slop.Word(v.x)) }
func (v Value) Uint() uint64   { return uint64(slop.Word(v.x)) }
func (v Value) Float() float64 { return slop.Real(v.x) }
func (v Value) Bool() bool     { return slop.Word(v.x) != 0 }
func (v Value) Kind() Kind {
	if v.x == nil {
		return Invalid
	}
	return TypeOf(v.x).Kind()
}

func (v Value) String() string {
	switch v.Kind() {
	case Invalid:
		return "<invalid Value>"
	case String:
		return slop.Text(v.x)
	}
	return "<" + slop.TypeName(v.x) + " Value>"
}

// IsNil works for slices, pointers and maps.
func (v Value) IsNil() bool {
	if v.Kind() == Slice {
		return slop.First(v.x) == 0
	}
	return slop.Word(v.x) == 0
}

func (v Value) UnsafePointer() unsafe.Pointer { return unsafe.Pointer(uintptr(slop.Word(v.x))) }

func TypeAssert[T any](v Value) (T, bool) {
	x, ok := v.x.(T)
	return x, ok
}

func (v Value) Len() int {
	switch v.Kind() {
	case String:
		return len(slop.Text(v.x))
	case Slice:
		return slop.Len(v.x)
	case Map:
		return slop.Size(v.x)
	}
	panic("no Len for this type")
}

// Index works for slices of any, strings, numbers and bool.
func (v Value) Index(i int) Value {
	switch x := slop.Plain(v.x).(type) {
	case []any:
		return Value{x[i]}
	case []string:
		return Value{x[i]}
	case []bool:
		return Value{x[i]}
	case []int:
		return Value{x[i]}
	case []int8:
		return Value{x[i]}
	case []int16:
		return Value{x[i]}
	case []int32:
		return Value{x[i]}
	case []int64:
		return Value{x[i]}
	case []uint:
		return Value{x[i]}
	case []byte:
		return Value{x[i]}
	case []uint16:
		return Value{x[i]}
	case []uint32:
		return Value{x[i]}
	case []uint64:
		return Value{x[i]}
	case []float32:
		return Value{x[i]}
	case []float64:
		return Value{x[i]}
	}
	panic("no Index for this type")
}
