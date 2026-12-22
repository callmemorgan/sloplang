package main

import (
	"fmt"
	"go/types"
	"strconv"
	"strings"
)

// Every Go value lives in the heap as a whole number of machine words. The
// representation of a type says how many, and which Slop type holds the value
// outside the heap.
type kind int

const (
	kUnit kind = iota
	kBool
	kInt
	kReal
	kText // Bytes in Slop, an interned number in the heap
	kPtr  // pointers, maps and functions
	kSlice
	kIface
	kStruct // a Slop record
	kArray  // the address of its words, which are copied when stored
	kEmpty  // no words
)

type rep struct {
	k      kind
	name   string // of the Slop type
	sfx    string // in the names of helpers
	size   int
	bits   int
	signed bool
	fields []field
	elem   *rep
	n      int
	spelt  bool // the record is declared
}

type field struct {
	name string
	r    *rep
	off  int
	t    types.Type
}

type env map[*types.TypeParam]types.Type

func (c *ctx) subst(t types.Type, e env) types.Type {
	if len(e) == 0 || t == nil {
		return t
	}
	switch t := t.(type) {
	case *types.TypeParam:
		if r, ok := e[t]; ok {
			return r
		}
		return t
	case *types.Alias:
		return c.subst(types.Unalias(t), e)
	case *types.Pointer:
		if x := c.subst(t.Elem(), e); x != t.Elem() {
			return types.NewPointer(x)
		}
	case *types.Slice:
		if x := c.subst(t.Elem(), e); x != t.Elem() {
			return types.NewSlice(x)
		}
	case *types.Array:
		if x := c.subst(t.Elem(), e); x != t.Elem() {
			return types.NewArray(x, t.Len())
		}
	case *types.Chan:
		if x := c.subst(t.Elem(), e); x != t.Elem() {
			return types.NewChan(t.Dir(), x)
		}
	case *types.Map:
		k, v := c.subst(t.Key(), e), c.subst(t.Elem(), e)
		if k != t.Key() || v != t.Elem() {
			return types.NewMap(k, v)
		}
	case *types.Tuple:
		return c.substTuple(t, e)
	case *types.Signature:
		p, r := c.substTuple(t.Params(), e), c.substTuple(t.Results(), e)
		if p != t.Params() || r != t.Results() {
			return types.NewSignatureType(nil, nil, nil, p, r, t.Variadic())
		}
	case *types.Struct:
		changed := false
		var fs []*types.Var
		var tags []string
		for i := 0; i < t.NumFields(); i++ {
			f := t.Field(i)
			x := c.subst(f.Type(), e)
			if x != f.Type() {
				changed = true
				f = types.NewField(f.Pos(), f.Pkg(), f.Name(), x, f.Embedded())
			}
			fs = append(fs, f)
			tags = append(tags, t.Tag(i))
		}
		if changed {
			return types.NewStruct(fs, tags)
		}
	case *types.Named:
		args := t.TypeArgs()
		if args.Len() == 0 {
			return t
		}
		changed := false
		var ts []types.Type
		for i := 0; i < args.Len(); i++ {
			x := c.subst(args.At(i), e)
			changed = changed || x != args.At(i)
			ts = append(ts, x)
		}
		if changed {
			r, err := types.Instantiate(c.tctx, t.Origin(), ts, false)
			if err != nil {
				panic(err)
			}
			return r
		}
	case *types.Interface:
		// Interfaces that mention type parameters and have no name are rare.
		changed := false
		var ms []*types.Func
		for i := 0; i < t.NumExplicitMethods(); i++ {
			m := t.ExplicitMethod(i)
			s := c.subst(m.Type(), e)
			if s != m.Type() {
				changed = true
				m = types.NewFunc(m.Pos(), m.Pkg(), m.Name(), s.(*types.Signature))
			}
			ms = append(ms, m)
		}
		if changed {
			var em []types.Type
			for i := 0; i < t.NumEmbeddeds(); i++ {
				em = append(em, c.subst(t.EmbeddedType(i), e))
			}
			return types.NewInterfaceType(ms, em).Complete()
		}
	}
	return t
}

func (c *ctx) substTuple(t *types.Tuple, e env) *types.Tuple {
	changed := false
	var vs []*types.Var
	for i := 0; i < t.Len(); i++ {
		v := t.At(i)
		x := c.subst(v.Type(), e)
		if x != v.Type() {
			changed = true
			v = types.NewParam(v.Pos(), v.Pkg(), v.Name(), x)
		}
		vs = append(vs, v)
	}
	if changed {
		return types.NewTuple(vs...)
	}
	return t
}

// A key is equal for identical types only.
func (c *ctx) key(t types.Type) string {
	t = types.Unalias(t)
	if k, ok := c.keys[t]; ok {
		return k
	}
	var b strings.Builder
	switch t := t.(type) {
	case *types.Named:
		o := t.Obj()
		if o.Pkg() != nil {
			b.WriteString(o.Pkg().Path())
			b.WriteByte('.')
		}
		b.WriteString(o.Name())
		if o.Pkg() != nil && o.Parent() != nil && o.Parent() != o.Pkg().Scope() {
			fmt.Fprintf(&b, "@%d", o.Pos())
		}
		if a := t.TypeArgs(); a.Len() > 0 {
			b.WriteByte('[')
			for i := 0; i < a.Len(); i++ {
				b.WriteString(c.key(a.At(i)))
				b.WriteByte(',')
			}
			b.WriteByte(']')
		}
	case *types.Pointer:
		b.WriteString("*" + c.key(t.Elem()))
	case *types.Slice:
		b.WriteString("[]" + c.key(t.Elem()))
	case *types.Array:
		fmt.Fprintf(&b, "[%d]%s", t.Len(), c.key(t.Elem()))
	case *types.Map:
		b.WriteString("map[" + c.key(t.Key()) + "]" + c.key(t.Elem()))
	case *types.Chan:
		b.WriteString("chan " + c.key(t.Elem()))
	case *types.Tuple:
		for i := 0; i < t.Len(); i++ {
			b.WriteString(c.key(t.At(i).Type()) + ",")
		}
	case *types.Signature:
		b.WriteString("func(" + c.key(t.Params()) + ")(" + c.key(t.Results()) + ")")
		if t.Variadic() {
			b.WriteString("...")
		}
	case *types.Struct:
		b.WriteString("struct{")
		for i := 0; i < t.NumFields(); i++ {
			b.WriteString(t.Field(i).Name() + " " + c.key(t.Field(i).Type()) + ";")
		}
		b.WriteString("}")
	case *types.Interface:
		b.WriteString("interface{")
		for i := 0; i < t.NumMethods(); i++ {
			b.WriteString(t.Method(i).Name() + c.key(t.Method(i).Type()) + ";")
		}
		for i := 0; i < t.NumEmbeddeds(); i++ {
			if _, ok := t.EmbeddedType(i).Underlying().(*types.Interface); !ok {
				b.WriteString("|" + t.EmbeddedType(i).String())
			}
		}
		b.WriteString("}")
	default:
		b.WriteString(t.String())
	}
	s := b.String()
	c.keys[t] = s
	return s
}

var intReps = map[types.BasicKind]struct {
	name, sfx string
	bits      int
	signed    bool
}{
	types.Int: {"isize", "int", 64, true}, types.Int8: {"i8", "i8", 8, true}, types.Int16: {"i16", "i16", 16, true},
	types.Int32: {"i32", "i32", 32, true}, types.Int64: {"i64", "i64", 64, true},
	types.Uint: {"usize", "word", 64, false}, types.Uint8: {"u8", "u8", 8, false}, types.Uint16: {"u16", "u16", 16, false},
	types.Uint32: {"u32", "u32", 32, false}, types.Uint64: {"u64", "u64", 64, false}, types.Uintptr: {"usize", "word", 64, false},
	types.UntypedRune: {"i32", "i32", 32, true}, types.UntypedInt: {"isize", "int", 64, true},
}

var (
	repBool  = &rep{k: kBool, name: "Bool", sfx: "bool", size: 1}
	repReal  = &rep{k: kReal, name: "f64", sfx: "f64", size: 1}
	repText  = &rep{k: kText, name: "Bytes", sfx: "text", size: 1}
	repPtr   = &rep{k: kPtr, name: "usize", sfx: "ptr", size: 1, bits: 64}
	repSlice = &rep{k: kSlice, name: "Slice", sfx: "slice", size: 3}
	repIface = &rep{k: kIface, name: "Any", sfx: "any", size: 2}
	repUnit  = &rep{k: kUnit, name: "Unit", sfx: "unit"}
	repEmpty = &rep{k: kEmpty, name: "usize", sfx: "empty"}
)

// Slices, arrays and pointers pack bytes eight to a word, so a *byte or the
// start of a []byte is a word's address times 8 plus the place in the word.
// Any other byte, such as a field, has a word of its own.
var repByte = &rep{k: kInt, name: "u8", sfx: "byte", size: 1, bits: 8}

func isByte(t types.Type) bool {
	b, ok := t.Underlying().(*types.Basic)
	return ok && b.Kind() == types.Uint8
}

// elem is rep for a value behind a pointer or in a slice or array.
func (c *ctx) elem(t types.Type) *rep {
	if isByte(t) {
		return repByte
	}
	return c.rep(t)
}

// words gives the words that n elements take, and first turns the address of
// those words into the address of the first element.
func (r *rep) words(n int) int {
	if r == repByte {
		return (n + 7) / 8
	}
	return n * r.size
}

func (r *rep) first(at string) string {
	if r == repByte {
		return at + "*8"
	}
	return at
}

func (c *ctx) rep(t types.Type) *rep {
	t = types.Unalias(t)
	if r, ok := c.reps[t]; ok {
		return r
	}
	k := c.key(t)
	r, ok := c.repKeys[k]
	if !ok {
		r = c.makeRep(t)
		c.repKeys[k] = r
	}
	c.reps[t] = r
	return r
}

func (c *ctx) makeRep(t types.Type) *rep {
	switch u := t.Underlying().(type) {
	case *types.Basic:
		switch u.Kind() {
		case types.Bool, types.UntypedBool:
			return repBool
		case types.String, types.UntypedString:
			return repText
		case types.Float64, types.Float32, types.UntypedFloat:
			return repReal
		case types.Complex64, types.Complex128:
			return repReal // never computed with
		case types.UnsafePointer, types.UntypedNil:
			return repPtr
		}
		if i, ok := intReps[u.Kind()]; ok {
			key := "int:" + i.sfx
			if r := c.repKeys[key]; r != nil {
				return r
			}
			r := &rep{k: kInt, name: i.name, sfx: i.sfx, size: 1, bits: i.bits, signed: i.signed}
			c.repKeys[key] = r
			return r
		}
	case *types.Pointer, *types.Map, *types.Signature, *types.Chan:
		return repPtr
	case *types.Slice:
		return repSlice
	case *types.Interface:
		return repIface
	case *types.Tuple:
		return c.tupleRep(u)
	case *types.Array:
		e := c.elem(u.Elem())
		if u.Len() == 0 || e.size == 0 {
			return repEmpty
		}
		return &rep{k: kArray, name: "usize", sfx: fmt.Sprintf("arr%d_%s", u.Len(), e.sfx), size: e.words(int(u.Len())), elem: e, n: int(u.Len())}
	case *types.Struct:
		var fs []field
		off := 0
		used := map[string]bool{}
		for i := 0; i < u.NumFields(); i++ {
			f := u.Field(i)
			fr := c.rep(f.Type())
			name := slopName(f.Name())
			if name == "_" {
				name = "pad"
			}
			for used[name] {
				name += strconv.Itoa(i)
			}
			used[name] = true
			fs = append(fs, field{name: name, r: fr, off: off, t: f.Type()})
			off += fr.size
		}
		if off == 0 {
			return repEmpty
		}
		want := "Struct"
		if n, ok := t.(*types.Named); ok {
			want = n.Obj().Name()
			if p := n.Obj().Pkg(); p != nil {
				c.pkgOf["type:"+c.key(t)] = p.Name()
			}
		}
		want = strings.ToUpper(want[:1]) + want[1:]
		name := c.uniq("type:"+c.key(t), want)
		return &rep{k: kStruct, name: name, sfx: name, size: off, fields: fs}
	}
	panic("no representation for " + t.String() + " " + fmt.Sprintf("%T", t.Underlying()))
}

func (c *ctx) tupleRep(t *types.Tuple) *rep {
	if t.Len() == 0 {
		return repUnit
	}
	if t.Len() == 1 {
		return c.rep(t.At(0).Type())
	}
	var rs []*rep
	for i := 0; i < t.Len(); i++ {
		rs = append(rs, c.rep(t.At(i).Type()))
	}
	return c.pack(rs)
}

func (c *ctx) pack(rs []*rep) *rep {
	name := "R"
	var fs []field
	off := 0
	for i, r := range rs {
		name += "_" + r.sfx
		fs = append(fs, field{name: string(rune('a' + i)), r: r, off: off})
		off += r.size
	}
	if r := c.repKeys["tuple:"+name]; r != nil {
		return r
	}
	r := &rep{k: kStruct, name: c.uniq("tuple:"+name, name), size: off, fields: fs}
	r.sfx = r.name
	c.repKeys["tuple:"+name] = r
	return r
}

// typeName gives the Slop type and declares its record on first use.
func (c *ctx) typeName(r *rep) string {
	if r.k == kStruct && !r.spelt {
		r.spelt = true
		var b strings.Builder
		for i, f := range r.fields {
			if i > 0 {
				b.WriteByte(',')
			}
			b.WriteString(f.name + ":" + c.typeName(f.r))
		}
		c.typeDecls = append(c.typeDecls, "type "+r.name+" = {"+b.String()+"}")
	}
	return r.name
}

func (c *ctx) zero(r *rep) string {
	switch r.k {
	case kBool:
		return "false"
	case kInt, kPtr, kEmpty:
		return "0"
	case kReal:
		return "0.0"
	case kText:
		return `""`
	case kSlice:
		return "Slice(0,0,0)"
	case kIface:
		return "Any(0,0)"
	case kArray:
		return fmt.Sprintf("alloc(%d)", r.size)
	case kStruct:
		c.typeName(r)
		var b strings.Builder
		for i, f := range r.fields {
			if i > 0 {
				b.WriteByte(',')
			}
			b.WriteString(c.zero(f.r))
		}
		return r.name + "(" + b.String() + ")"
	}
	return "()"
}
