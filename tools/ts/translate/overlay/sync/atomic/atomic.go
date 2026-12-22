// Package atomic for a program with one thread.
package atomic

type Bool struct{ v bool }

func (x *Bool) Load() bool   { return x.v }
func (x *Bool) Store(v bool) { x.v = v }
func (x *Bool) Swap(v bool) bool {
	old := x.v
	x.v = v
	return old
}
func (x *Bool) CompareAndSwap(old, v bool) bool {
	if x.v != old {
		return false
	}
	x.v = v
	return true
}

type Int32 struct{ v int32 }

func (x *Int32) Load() int32       { return x.v }
func (x *Int32) Store(v int32)     { x.v = v }
func (x *Int32) Add(d int32) int32 { x.v += d; return x.v }
func (x *Int32) CompareAndSwap(old, v int32) bool {
	if x.v != old {
		return false
	}
	x.v = v
	return true
}

type Int64 struct{ v int64 }

func (x *Int64) Load() int64       { return x.v }
func (x *Int64) Store(v int64)     { x.v = v }
func (x *Int64) Add(d int64) int64 { x.v += d; return x.v }
func (x *Int64) CompareAndSwap(old, v int64) bool {
	if x.v != old {
		return false
	}
	x.v = v
	return true
}

type Uint32 struct{ v uint32 }

func (x *Uint32) Load() uint32        { return x.v }
func (x *Uint32) Store(v uint32)      { x.v = v }
func (x *Uint32) Add(d uint32) uint32 { x.v += d; return x.v }
func (x *Uint32) Or(m uint32) uint32 {
	old := x.v
	x.v |= m
	return old
}
func (x *Uint32) And(m uint32) uint32 {
	old := x.v
	x.v &= m
	return old
}
func (x *Uint32) CompareAndSwap(old, v uint32) bool {
	if x.v != old {
		return false
	}
	x.v = v
	return true
}

type Uint64 struct{ v uint64 }

func (x *Uint64) Load() uint64        { return x.v }
func (x *Uint64) Store(v uint64)      { x.v = v }
func (x *Uint64) Add(d uint64) uint64 { x.v += d; return x.v }
func (x *Uint64) CompareAndSwap(old, v uint64) bool {
	if x.v != old {
		return false
	}
	x.v = v
	return true
}

type Pointer[T any] struct{ p *T }

func (x *Pointer[T]) Load() *T   { return x.p }
func (x *Pointer[T]) Store(v *T) { x.p = v }
func (x *Pointer[T]) Swap(v *T) *T {
	old := x.p
	x.p = v
	return old
}
func (x *Pointer[T]) CompareAndSwap(old, v *T) bool {
	if x.p != old {
		return false
	}
	x.p = v
	return true
}

type Value struct{ v any }

func (x *Value) Load() any   { return x.v }
func (x *Value) Store(v any) { x.v = v }

func AddInt32(p *int32, d int32) int32     { *p += d; return *p }
func AddUint32(p *uint32, d uint32) uint32 { *p += d; return *p }
func AddInt64(p *int64, d int64) int64     { *p += d; return *p }
func AddUint64(p *uint64, d uint64) uint64 { *p += d; return *p }
func LoadUint32(p *uint32) uint32          { return *p }
func LoadUint64(p *uint64) uint64          { return *p }
func LoadInt32(p *int32) int32             { return *p }
func StoreUint32(p *uint32, v uint32)      { *p = v }
func StoreInt32(p *int32, v int32)         { *p = v }
