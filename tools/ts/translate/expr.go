package main

import (
	"fmt"
	"go/ast"
	"go/constant"
	"go/token"
	"go/types"
	"math"
	"strconv"
	"strings"
	"unicode/utf8"
)

const (
	pIf   = 0
	pLor  = 10
	pLand = 20
	pCmp  = 30
	pOr   = 40
	pXor  = 45
	pAnd  = 50
	pShl  = 60
	pAdd  = 70
	pMul  = 80
	pUn   = 90
	pAtom = 100
)

// ex is a Slop expression. Its state says whether later statements could
// change it (1) or it does something itself (2).
type ex struct {
	s     string
	p     int
	st    int
	r     *rep
	lit   bool // a bare number, which takes its type from the context
	zero  bool
	fresh bool // an array that nothing else refers to
}

func (e ex) at(p int) string {
	if e.p < p {
		return "(" + e.s + ")"
	}
	return e.s
}

func atom(s string, st int, r *rep) ex { return ex{s: s, p: pAtom, st: st, r: r} }

// snapshot copies an array, because its address would show later changes.
func (f *fn) snapshot(v ex) ex {
	if v.r == nil || v.r.k != kArray || v.fresh {
		return v
	}
	return ex{s: f.c.load(v.r, v.s), p: pAtom, st: 2, r: v.r, fresh: true}
}

// hold is a snapshot that lasts for the rest of a statement or loop. It can
// live in the frame.
func (f *fn) hold(v ex) ex {
	if v.r == nil || v.r.k != kArray || v.fresh {
		return v
	}
	if f.c.escapes == nil || f.yield != nil || f.root == nil {
		return f.spill(f.snapshot(v), "held")
	}
	at := f.fresh("held")
	f.line("let %s=%s", at, f.spot(v.r.size))
	f.line("%s", f.c.store(v.r, at, v.s))
	return atom(at, 0, v.r)
}

func worst(xs ...ex) int {
	st := 0
	for _, x := range xs {
		st = max(st, x.st)
	}
	return st
}

// operands evaluates in order. When a later one needs statements of its own,
// the earlier ones move into variables first.
func (f *fn) operands(fs ...func() ex) []ex {
	var out []ex
	for _, g := range fs {
		n := len(f.out)
		v := g()
		if grown := len(f.out) - n; grown > 0 {
			at := n
			for j := range out {
				if out[j].st == 0 {
					continue
				}
				name := f.early("v")
				t := ""
				if out[j].lit {
					t = ":" + f.c.typeName(out[j].r)
				}
				f.insert(at, "let "+name+t+"="+out[j].s)
				at++
				out[j] = atom(name, 0, out[j].r)
			}
		}
		out = append(out, v)
	}
	return out
}

// sub collects the statements of a nested block.
func (f *fn) sub(g func()) ([]string, map[string]bool) {
	saved := f.out
	f.out = nil
	f.push()
	g()
	scope := f.scopes[len(f.scopes)-1]
	f.pop()
	r := f.out
	f.out = saved
	return r, scope
}

// resume carries on inside a block that sub began.
func (f *fn) resume(lines []string, scope map[string]bool) {
	f.scopes = append(f.scopes, scope)
	f.ind++
	f.out = append(f.out, lines...)
}

func (f *fn) zeroEx(t types.Type) ex {
	r := f.c.rep(t)
	return ex{s: f.c.zero(r), p: pAtom, r: r, lit: r.k == kInt || r.k == kPtr || r.k == kEmpty, zero: true, fresh: r.k == kArray, st: map[bool]int{true: 2}[r.k == kArray]}
}

func isNamedInt(t types.Type) bool {
	n, ok := types.Unalias(t).(*types.Named)
	return ok && n.Obj().Pkg() != nil
}

func constName(info *types.Info, e ast.Expr) *types.Const {
	switch e := e.(type) {
	case *ast.ParenExpr:
		return constName(info, e.X)
	case *ast.Ident:
		c, _ := info.Uses[e].(*types.Const)
		return c
	case *ast.SelectorExpr:
		c, _ := info.Uses[e.Sel].(*types.Const)
		return c
	}
	return nil
}

func (f *fn) constantEx(e ast.Expr, v constant.Value, t types.Type) ex {
	r := f.c.rep(t)
	switch r.k {
	case kBool:
		return atom(strconv.FormatBool(constant.BoolVal(v)), 0, r)
	case kText:
		return f.textLiteral(constant.StringVal(v))
	case kReal:
		x, _ := constant.Float64Val(v)
		if _, ok := t.Underlying().(*types.Basic); ok && t.Underlying().(*types.Basic).Kind() == types.Float32 {
			x32, _ := constant.Float32Val(v)
			x = float64(x32)
		}
		return f.real(x)
	case kInt, kPtr:
		if o := constName(f.q.Info, e); o != nil && isNamedInt(o.Type()) && o.Pkg() != nil && o.Parent() == o.Pkg().Scope() && f.c.rep(o.Type()) == r {
			return atom(f.c.constant(o), 0, r)
		}
		return f.integer(constant.ToInt(v), r)
	}
	f.bad(e, "constant of type %s", t)
	return atom("0", 0, r)
}

func (f *fn) integer(v constant.Value, r *rep) ex {
	if constant.Sign(v) < 0 {
		return ex{s: "(" + v.ExactString() + ")", p: pAtom, r: r, lit: true}
	}
	return ex{s: v.ExactString(), p: pAtom, r: r, lit: true, zero: constant.Sign(v) == 0}
}

func (f *fn) real(x float64) ex {
	if math.IsInf(x, 0) || math.IsNaN(x) {
		return atom("0.0", 0, repReal)
	}
	s := strconv.FormatFloat(math.Abs(x), 'g', -1, 64)
	s = strings.Replace(s, "e+", "e", 1)
	if !strings.ContainsAny(s, ".e") {
		s += ".0"
	}
	if x < 0 || x == 0 && math.Signbit(x) {
		return ex{s: "(-" + s + ")", p: pAtom, r: repReal}
	}
	return atom(s, 0, repReal)
}

// Slop literals hold UTF-8 without control bytes. Other text is built from parts.
func (f *fn) textLiteral(s string) ex {
	plain := utf8.ValidString(s)
	for i := 0; i < len(s) && plain; i++ {
		if s[i] < 32 && s[i] != '\n' && s[i] != '\r' && s[i] != '\t' || s[i] == 127 {
			plain = false
		}
	}
	if plain {
		r := atom(quote(s), 0, repText)
		r.zero = s == ""
		return r
	}
	name := f.c.helper("text:"+s, "text_raw", func(name string) string {
		var b strings.Builder
		at := f.c.globalNext
		f.c.globalNext++
		fmt.Fprintf(&b, "fn %s(self:G)->Bytes = {\n  let kept=heap_get(self.h,%d)\n  if kept!=0 { return text_of(kept) }\n  let b=buffer()\n", name, at)
		i := 0
		if len(s) > 8192 { // like a picture from go:embed
			// One statement for each byte would take the compilers minutes.
			pairs := make([]byte, 0, 2*len(s))
			for _, ch := range []byte(s) {
				pairs = append(pairs, 'a'+ch>>4, 'a'+ch&15)
			}
			fmt.Fprintf(&b, "  let pairs=%s\n  for i in 0..%d { buf_push(b,u8((usize(pairs[2*i])-97)*16+usize(pairs[2*i+1])-97)) }\n", quote(string(pairs)), len(s))
			i = len(s)
		}
		for i < len(s) {
			j := i
			for j < len(s) {
				r, n := utf8.DecodeRuneInString(s[j:])
				if r == utf8.RuneError && n <= 1 || r < 32 || r == 127 {
					break
				}
				j += n
			}
			if j > i {
				b.WriteString("  buf_append(b," + quote(s[i:j]) + ")\n")
				i = j
			}
			if i < len(s) {
				fmt.Fprintf(&b, "  buf_push(b,%d)\n", s[i])
				i++
			}
		}
		fmt.Fprintf(&b, "  let s=buf_bytes(b)\n  heap_set(self.h,%d,text_id(s))\n  s\n}", at)
		return b.String()
	})
	return atom(name+"()", 0, repText)
}

func (f *fn) isNil(e ast.Expr) bool {
	tv, ok := f.q.Info.Types[e]
	return ok && tv.IsNil()
}

// to evaluates an expression and gives it the type of its destination.
func (f *fn) to(e ast.Expr, t types.Type) ex {
	if t == types.Typ[types.Invalid] {
		panic(unknown{e.Pos(), lacking})
	}
	if f.isNil(e) {
		return f.zeroEx(t)
	}
	return f.convert(f.expr(e), f.typeOf(e), t)
}

func isIface(t types.Type) bool {
	_, ok := t.Underlying().(*types.Interface)
	return ok
}

func (f *fn) convert(v ex, from, to types.Type) ex {
	if to == nil {
		return v
	}
	if isIface(to) && !isIface(from) {
		if b, ok := from.(*types.Basic); ok && b.Kind() == types.UntypedNil {
			return f.zeroEx(to)
		}
		if b, ok := from.(*types.Basic); ok && b.Info()&types.IsUntyped != 0 {
			from = types.Default(from)
		}
		v = f.snapshot(f.typed(v))
		if v.r != nil && v.r.k == kEmpty {
			f.discard(v)
			v = f.zeroEx(from)
		}
		return ex{s: f.c.box2iface(from, v.s), p: pAtom, st: max(v.st, 1), r: repIface}
	}
	if _, ok := to.Underlying().(*types.Struct); ok {
		return f.recast(v, f.c.rep(from), f.c.rep(to))
	}
	return v
}

// recast gives a record the type of another one with the same fields.
func (f *fn) recast(v ex, from, to *rep) ex {
	if from == to {
		v.r = to
		return v
	}
	t := f.spill(v, "v")
	var parts []string
	for i, x := range from.fields {
		part := atom(t.s+"."+x.name, 0, x.r)
		if y := to.fields[i].r; x.r.k == kStruct {
			part = f.recast(part, x.r, y)
		}
		parts = append(parts, part.s)
	}
	return ex{s: f.c.typeName(to) + "(" + strings.Join(parts, ",") + ")", p: pAtom, st: t.st, r: to}
}

// typed spells out the type of a bare number.
func (f *fn) typed(v ex) ex {
	if v.lit && v.r != nil && v.r.k == kInt && v.r.name != "usize" {
		return ex{s: v.r.name + "(" + strings.Trim(v.s, "()") + ")", p: pAtom, r: v.r, st: v.st}
	}
	return v
}

func (f *fn) expr(e ast.Expr) ex { return f.shallow(f.anyExpr(e)) }

// shallow moves a value into a variable when it has more calls inside each
// other than Slop's parser allows.
func (f *fn) shallow(v ex) ex {
	depth, most := 0, 0
	for i := 0; i < len(v.s) && len(v.s) > 200; i++ {
		switch v.s[i] {
		case '(':
			depth++
			most = max(most, depth)
		case ')':
			depth--
		}
	}
	if most < 30 || v.r == nil || v.r.k == kUnit {
		return v
	}
	n := f.fresh("part")
	f.let(n, v, v.r, false)
	return ex{s: n, p: pAtom, r: v.r, fresh: v.fresh}
}

func (f *fn) anyExpr(e ast.Expr) ex {
	if tv, ok := f.q.Info.Types[e]; ok && tv.Value != nil {
		t := f.c.subst(tv.Type, f.e)
		return f.constantEx(e, tv.Value, t)
	}
	switch e := e.(type) {
	case *ast.ParenExpr:
		return f.expr(e.X)
	case *ast.Ident:
		return f.ident(e)
	case *ast.SelectorExpr:
		return f.selector(e)
	case *ast.StarExpr:
		return f.load(f.place(e))
	case *ast.IndexExpr:
		return f.index(e)
	case *ast.IndexListExpr:
		return f.funcValue(e)
	case *ast.SliceExpr:
		return f.slice(e)
	case *ast.UnaryExpr:
		return f.unary(e)
	case *ast.BinaryExpr:
		return f.binary(e)
	case *ast.CallExpr:
		return f.call(e)
	case *ast.CompositeLit:
		return f.composite(e, f.typeOf(e))
	case *ast.FuncLit:
		return f.closure(e)
	case *ast.TypeAssertExpr:
		return f.assert(e, false)
	}
	return atom(f.trapValue(e, "expression %T", e), 2, f.c.rep(f.typeOf(e)))
}

func (f *fn) trapValue(n ast.Node, format string, args ...any) string {
	f.line("%s", f.c.gap(f.bad(n, format, args...)))
	if e, ok := n.(ast.Expr); ok {
		return f.c.zero(f.c.rep(f.typeOf(e)))
	}
	return "0"
}

func (f *fn) ident(e *ast.Ident) ex {
	switch o := f.q.Info.Uses[e].(type) {
	case *types.Var:
		return f.load(f.place(e))
	case *types.Func:
		return f.funcValue(e)
	case *types.Nil:
		return atom("0", 0, repPtr)
	case nil:
		if o := f.q.Info.Defs[e]; o != nil {
			return f.load(f.place(e))
		}
	default:
		_ = o
	}
	return atom(f.trapValue(e, "name %s", e.Name), 2, repPtr)
}

// A place is somewhere a value can be read from and written to.
type place struct {
	kind placeKind
	v    ex   // a value, or the address of one
	st   *rep // the record that field i belongs to, when i >= 0
	i    int
	r    *rep
	t    types.Type
	l    *lvar // a local record
	path []int
	m, k ex // a map entry
	mt   *types.Map
}

type placeKind int

const (
	atHeap placeKind = iota
	asValue
	asLocal
	inMap
	nowhere
)

func (f *fn) place(e ast.Expr) place {
	t := f.typeOf(e)
	switch e := e.(type) {
	case *ast.ParenExpr:
		return f.place(e.X)
	case *ast.Ident:
		if e.Name == "_" {
			return place{kind: nowhere}
		}
		o := f.q.Info.Uses[e]
		if o == nil {
			o = f.q.Info.Defs[e]
		}
		v, ok := o.(*types.Var)
		if !ok {
			break
		}
		if l := f.vars[v]; l != nil {
			if l.boxed {
				return place{kind: atHeap, v: atom(l.name, 0, repPtr), i: -1, r: l.r, t: t}
			}
			return place{kind: asLocal, l: l, r: l.r, t: t}
		}
		if v.Pkg() != nil && v.Parent() == v.Pkg().Scope() {
			return place{kind: atHeap, v: atom(f.c.global(v), 0, repPtr), i: -1, r: f.c.rep(v.Type()), t: t}
		}
		return place{kind: asValue, v: atom(f.trapValue(e, "variable %s in %s", e.Name, f.name), 0, f.c.rep(t)), r: f.c.rep(t), t: t}
	case *ast.StarExpr:
		return place{kind: atHeap, v: f.expr(e.X), i: -1, r: f.c.elem(t), t: t}
	case *ast.SelectorExpr:
		if s := f.q.Info.Selections[e]; s != nil && s.Kind() == types.FieldVal {
			p := f.place2(e.X)
			return f.walkPath(p, s.Index())
		}
		if v, ok := f.q.Info.Uses[e.Sel].(*types.Var); ok {
			return place{kind: atHeap, v: atom(f.c.global(v), 0, repPtr), i: -1, r: f.c.rep(v.Type()), t: t}
		}
	case *ast.IndexExpr:
		xt := f.typeOf(e.X)
		switch u := xt.Underlying().(type) {
		case *types.Slice:
			r := f.c.elem(u.Elem())
			v := f.operands(func() ex { return f.expr(e.X) }, func() ex { return f.indexValue(e.Index) })
			return place{kind: atHeap, v: ex{s: fmt.Sprintf("item(%s,%s,%d)", v[0].s, v[1].s, r.size), p: pAtom, st: max(1, worst(v...)), r: repPtr}, i: -1, r: r, t: t}
		case *types.Array, *types.Pointer:
			a, ok := u.(*types.Array)
			var base ex
			r := f.c.elem(t)
			v := f.operands(func() ex {
				if ok {
					base = f.address(f.place2(e.X))
				} else {
					a = u.(*types.Pointer).Elem().Underlying().(*types.Array)
					base = f.expr(e.X)
				}
				return base
			}, func() ex { return f.indexValue(e.Index) })
			return place{kind: atHeap, v: ex{s: fmt.Sprintf("cell(%s,%s,%d,%d)", r.first(v[0].at(pMul)), v[1].s, a.Len(), r.size), p: pAtom, st: worst(v...), r: repPtr}, i: -1, r: r, t: t}
		case *types.Map:
			v := f.operands(func() ex { return f.expr(e.X) }, func() ex { return f.to(e.Index, u.Key()) })
			return place{kind: inMap, m: v[0], k: v[1], mt: u, r: f.c.rep(u.Elem()), t: t}
		}
	}
	v := f.expr(e)
	return place{kind: asValue, v: v, r: f.c.rep(t), t: t}
}

// place2 also follows expressions whose address Go would not give out.
func (f *fn) place2(e ast.Expr) place { return f.place(e) }

func (f *fn) walkPath(p place, index []int) place {
	for _, i := range index {
		if ptr, ok := p.t.Underlying().(*types.Pointer); ok {
			v := f.load(p)
			t := ptr.Elem()
			p = place{kind: atHeap, v: v, i: -1, r: f.c.rep(t), t: t}
		}
		p = f.field(p, i)
	}
	return p
}

func (f *fn) field(p place, i int) place {
	st, ok := p.t.Underlying().(*types.Struct)
	if !ok {
		panic("field of " + p.t.String())
	}
	t := st.Field(i).Type()
	r := f.c.rep(t)
	if p.r.k == kEmpty {
		if p.kind == inMap {
			p.v = f.load(p)
			p.v.st = 2 // The map or the key can come from a call.
		}
		f.drop(p.v)
		return place{kind: asValue, v: f.zeroEx(t), r: r, t: t}
	}
	switch p.kind {
	case atHeap:
		return place{kind: atHeap, v: f.address(p), st: p.r, i: i, r: r, t: t}
	case asLocal:
		return place{kind: asLocal, l: p.l, path: append(append([]int{}, p.path...), i), r: r, t: t}
	case inMap:
		p = place{kind: asValue, v: f.load(p), r: p.r, t: p.t}
	}
	f.c.typeName(p.r)
	return place{kind: asValue, v: ex{s: p.v.at(pAtom) + "." + p.r.fields[i].name, p: pAtom, st: p.v.st, r: r}, r: r, t: t}
}

func (f *fn) address(p place) ex {
	switch p.kind {
	case atHeap:
		if p.i < 0 {
			return p.v
		}
		if p.st.fields[p.i].off == 0 {
			return p.v
		}
		return ex{s: f.c.fieldAddr(p.st, p.i) + "(" + p.v.s + ")", p: pAtom, st: p.v.st, r: repPtr}
	case asLocal, asValue, inMap:
		// Only arrays and calls on values get here. They get a cell.
		v := f.load(p)
		if p.r.k == kArray {
			return v
		}
		if p.r.k == kEmpty {
			f.discard(v)
			return atom("1", 0, repPtr)
		}
		return ex{s: f.c.boxer(p.r) + "(" + v.s + ")", p: pAtom, st: 2, r: repPtr}
	}
	return atom("0", 0, repPtr)
}

// pointer is address for a pointer that the program can see.
func (f *fn) pointer(p place) ex {
	a := f.address(p)
	if p.r.k == kInt && p.r.name == "u8" && p.r != repByte {
		return ex{s: a.at(pMul) + "*8", p: pMul, st: a.st, r: repPtr}
	}
	return a
}

func (f *fn) load(p place) ex {
	v := f.loadAs(p)
	if v.r == repByte {
		v.r = f.c.rep(types.Typ[types.Uint8])
	}
	return v
}

func (f *fn) loadAs(p place) ex {
	switch p.kind {
	case atHeap:
		if p.r.k == kEmpty {
			f.drop(p.v)
			return atom("0", 0, p.r)
		}
		if p.i >= 0 {
			if p.r.k == kArray {
				return ex{s: f.address(p).s, p: pAtom, st: max(1, p.v.st), r: p.r}
			}
			return ex{s: f.c.fieldLoad(p.st, p.i) + "(" + p.v.s + ")", p: pAtom, st: max(1, p.v.st), r: p.r}
		}
		if p.r.k == kArray {
			return ex{s: p.v.s, p: p.v.p, st: max(1, p.v.st), r: p.r}
		}
		// An element of a slice reads better as one call.
		if s, ok := strings.CutPrefix(p.v.s, "item("); ok && strings.HasSuffix(s, fmt.Sprintf(",%d)", p.r.size)) {
			g := f.c.helper("in:"+p.r.sfx, p.r.sfx+"_in", func(name string) string {
				return "fn " + name + "(self:G,s:Slice,i:isize)->" + f.c.typeName(p.r) + " = " + f.c.load(p.r, fmt.Sprintf("item(s,i,%d)", p.r.size))
			})
			return ex{s: g + "(" + strings.TrimSuffix(s, fmt.Sprintf(",%d)", p.r.size)) + ")", p: pAtom, st: max(1, p.v.st), r: p.r}
		}
		return ex{s: f.c.load(p.r, p.v.s), p: pAtom, st: max(1, p.v.st), r: p.r}
	case asValue:
		return p.v
	case asLocal:
		s := p.l.name
		r := p.l.r
		for _, i := range p.path {
			f.c.typeName(r)
			s += "." + r.fields[i].name
			r = r.fields[i].r
		}
		st := 0
		if p.l.mut {
			st = 1
		}
		return ex{s: s, p: pAtom, st: st, r: r}
	case inMap:
		return f.mapGet(p, false)
	}
	return atom("0", 0, repPtr)
}

func (f *fn) mapKey(p place) (kr, vr *rep) { return f.c.rep(p.mt.Key()), f.c.rep(p.mt.Elem()) }

func (c *ctx) find(kr *rep, m, k string) string {
	return c.lookup("find", kr, m, c.canonical(kr, k, "false"))
}

func (c *ctx) slot(kr *rep, m, k string) string {
	return c.lookup("slot", kr, m, c.canonical(kr, k, "true"))
}

// lookup finds or makes the place of a canonical key. One word goes in
// directly. Longer keys are laid out in the heap.
func (c *ctx) lookup(how string, kr *rep, m, k string) string {
	if kr.size == 1 {
		return "map_" + how + "(" + m + "," + c.toWord(kr, k) + ")"
	}
	return "map_" + how + "_wide(" + m + "," + c.wideKey(kr) + "(" + k + "))"
}

func (c *ctx) wideKey(kr *rep) string {
	return c.helper("wide:"+kr.sfx, "key_"+kr.sfx, func(name string) string {
		// Each type of key has words of its own among the globals.
		at := fmt.Sprint(c.globalNext)
		c.globalNext += max(kr.size, 1)
		return "fn " + name + "(self:G,k:" + c.typeName(kr) + ")->usize = {\n  " + c.store(kr, at, "k") + "\n  " + at + "\n}"
	})
}

func (f *fn) mapGet(p place, ok bool) ex {
	c := f.c
	kr, vr := f.mapKey(p)
	st := max(1, worst(p.m, p.k))
	if ok {
		res := c.pack([]*rep{vr, repBool})
		n := c.helper("look:"+kr.sfx+":"+vr.sfx, "look_"+kr.sfx+"_"+vr.sfx, func(name string) string {
			t := c.typeName(res)
			return "fn " + name + "(self:G,m:usize,k:" + c.typeName(kr) + ")->" + t + " = {\n  let p=" + c.find(kr, "m", "k") + "\n  if p==0 then " + t + "(" + c.zero(vr) + ",false) else " + t + "(" + c.load(vr, "p") + ",true)\n}"
		})
		return ex{s: n + "(" + p.m.s + "," + p.k.s + ")", p: pAtom, st: st, r: res}
	}
	n := c.helper("get:"+kr.sfx+":"+vr.sfx, "get_"+kr.sfx+"_"+vr.sfx, func(name string) string {
		return "fn " + name + "(self:G,m:usize,k:" + c.typeName(kr) + ")->" + c.typeName(vr) + " = {\n  let p=" + c.find(kr, "m", "k") + "\n  if p==0 then " + c.zero(vr) + " else " + c.load(vr, "p") + "\n}"
	})
	return ex{s: n + "(" + p.m.s + "," + p.k.s + ")", p: pAtom, st: st, r: vr}
}

func (c *ctx) mapSetter(kr, vr *rep) string {
	return c.helper("set:"+kr.sfx+":"+vr.sfx, "set_"+kr.sfx+"_"+vr.sfx, func(name string) string {
		s := c.store(vr, "p", "v")
		if s == "" {
			s = "()"
		}
		return "fn " + name + "(self:G,m:usize,k:" + c.typeName(kr) + ",v:" + c.typeName(vr) + ")->Unit = {\n  let p=" + c.slot(kr, "m", "k") + "\n  " + s + "\n}"
	})
}

// save writes a value to a place.
func (f *fn) save(p place, v ex) {
	switch p.kind {
	case nowhere:
		f.discard(v)
	case atHeap:
		if p.r.k == kEmpty {
			f.drop(p.v)
			f.discard(v)
			return
		}
		if p.i >= 0 && p.r.k != kArray {
			f.line("%s(%s,%s)", f.c.fieldStore(p.st, p.i), p.v.s, v.s)
			return
		}
		f.stmtLine(f.c.store(p.r, f.address(p).s, v.s))
	case asLocal:
		s := v.s
		for n := len(p.path) - 1; n >= 0; n-- {
			r := p.l.r
			base := p.l.name
			for _, i := range p.path[:n] {
				base += "." + r.fields[i].name
				r = r.fields[i].r
			}
			var parts []string
			for i, fd := range r.fields {
				if i == p.path[n] {
					parts = append(parts, s)
				} else {
					parts = append(parts, base+"."+fd.name)
				}
			}
			s = f.c.typeName(r) + "(" + strings.Join(parts, ",") + ")"
		}
		f.line("%s=%s", p.l.name, s)
	case inMap:
		kr, vr := f.mapKey(p)
		f.line("%s(%s,%s,%s)", f.c.mapSetter(kr, vr), p.m.s, p.k.s, v.s)
	default:
		if p.r.k == kEmpty {
			f.discard(v)
			return
		}
		f.line("trap(%s)", quote("assignment to a value"))
	}
}

// steady makes the parts of a place safe to use twice.
func (f *fn) steady(p place) place {
	switch p.kind {
	case atHeap:
		if p.v.st > 0 {
			p.v = f.spill(p.v, "p")
		}
	case inMap:
		p.m = f.spill(p.m, "m")
		p.k = f.spill(f.hold(p.k), "k")
	}
	return p
}

func (f *fn) indexValue(e ast.Expr) ex {
	return f.toInt(f.wholeNumber(e), f.c.rep(types.Typ[types.Int]))
}

// wholeNumber evaluates an index, a size or a shift count. Go also takes a constant
// such as 2.0 there.
func (f *fn) wholeNumber(e ast.Expr) ex {
	if v := f.q.Info.Types[e].Value; v != nil && f.c.rep(f.typeOf(e)).k == kReal {
		return f.integer(constant.ToInt(v), f.c.rep(types.Typ[types.Int]))
	}
	return f.expr(e)
}

// right evaluates the second operand of an operator.
func (f *fn) right(op token.Token, e ast.Expr) ex {
	if op == token.SHL || op == token.SHR {
		return f.wholeNumber(e)
	}
	return f.expr(e)
}

func (f *fn) toInt(v ex, to *rep) ex {
	from := v.r
	if from == to || from.name == to.name || v.lit {
		v.r = to
		return v
	}
	return ex{s: f.c.intCast(from, to) + "(" + v.s + ")", p: pAtom, st: v.st, r: to}
}

// intCast keeps the value when it fits and wraps like Go when it does not.
func (c *ctx) intCast(from, to *rep) string {
	fits := to.bits > from.bits && (to.signed || !from.signed) || to.bits == from.bits && to.signed == from.signed
	if fits {
		return to.name
	}
	return c.helper("cast:"+from.name+":"+to.name, to.sfx+"_from_"+from.sfx, func(name string) string {
		w := "usize(x)"
		if from.name == "usize" {
			w = "x"
		} else if from.signed {
			w = from.sfx + "_word(x)"
		}
		mask := ""
		if to.bits < 64 {
			mask = fmt.Sprintf("&%d", uint64(1)<<to.bits-1)
		}
		body := ""
		switch {
		case !to.signed && to.name == "usize":
			body = w
		case !to.signed:
			body = to.name + "(" + w + mask + ")"
		case to.bits == 64:
			body = "word_" + to.sfx + "(" + w + ")"
		default:
			half := uint64(1) << (to.bits - 1)
			body = fmt.Sprintf("{\n  let w=%s%s\n  if w<%d then %s(w) else ~%s(%d-w)\n}", w, mask, half, to.name, to.name, uint64(1)<<to.bits-1)
		}
		return "fn " + name + "(x:" + from.name + ")->" + to.name + " !{} = " + body
	})
}

func (f *fn) selector(e *ast.SelectorExpr) ex {
	s := f.q.Info.Selections[e]
	if s == nil {
		switch f.q.Info.Uses[e.Sel].(type) {
		case *types.Var:
			return f.load(f.place(e))
		case *types.Func:
			return f.funcValue(e)
		}
		return atom(f.trapValue(e, "selector %s", e.Sel.Name), 2, f.c.rep(f.typeOf(e)))
	}
	switch s.Kind() {
	case types.FieldVal:
		return f.load(f.place(e))
	case types.MethodVal:
		// A bound method keeps its receiver.
		sig := f.typeOf(e).(*types.Signature)
		ps, res := f.c.sigReps(sig)
		recv, rr, call := f.boundMethod(e)
		id := f.c.addClosure(ps, res, "")
		var args []string
		for i := range ps {
			args = append(args, fmt.Sprintf("a%d", i))
		}
		l := f.c.closures[callKey(ps, res)]
		(*l)[len(*l)-1].call = call(f.c.load(rr, "f+1"), args)
		maker := f.c.closureMaker(id, "bound_"+e.Sel.Name, []*rep{rr})
		f.c.makerID[maker] = id
		made := maker + "(" + recv.s + ")"
		if !rr.holdsArray() && f.inFrame(e.Sel.Pos()-1) {
			made = f.framedClosure(made, []*rep{rr})
		}
		return ex{s: made, p: pAtom, st: 2, r: repPtr}
	case types.MethodExpr:
		return f.funcValue(e)
	}
	return atom("0", 0, repPtr)
}

// boundMethod evaluates a receiver and says how to call the method on it.
func (f *fn) boundMethod(e *ast.SelectorExpr) (ex, *rep, func(recv string, args []string) string) {
	recv, name := f.receiver(e)
	return recv, recv.r, func(r string, args []string) string {
		return name + "(" + strings.Join(append([]string{r}, args...), ",") + ")"
	}
}

// receiver evaluates x in x.m() as the method wants it.
func (f *fn) receiver(e *ast.SelectorExpr) (ex, string) {
	s := f.q.Info.Selections[e]
	t := f.typeOf(e.X)
	m := s.Obj().(*types.Func)
	index := s.Index()
	if types.IsInterface(s.Recv()) || !types.Identical(s.Recv(), t) {
		// The type of x can depend on a type parameter.
		if !types.Identical(s.Recv(), t) || isTypeParam(s.Recv()) {
			obj, ix, _ := types.LookupFieldOrMethod(t, true, m.Pkg(), m.Name())
			if o, ok := obj.(*types.Func); ok {
				m, index = o, ix
			}
		}
	}
	p := f.place(e.X)
	return f.methodPlace(p, m, index, f.targs(e.Sel))
}

func isTypeParam(t types.Type) bool {
	_, ok := types.Unalias(t).(*types.TypeParam)
	return ok
}

func (f *fn) targs(id *ast.Ident) []types.Type {
	in, ok := f.q.Info.Instances[id]
	if !ok {
		return nil
	}
	var out []types.Type
	for i := 0; i < in.TypeArgs.Len(); i++ {
		out = append(out, f.c.subst(in.TypeArgs.At(i), f.e))
	}
	return out
}

func (f *fn) methodPlace(p place, m *types.Func, index []int, targs []types.Type) (ex, string) {
	p = f.walkPath(p, index[:len(index)-1])
	if len(index) > 1 {
		// Look the method up again, now on the embedded type itself.
		if obj, _, _ := types.LookupFieldOrMethod(p.t, true, m.Pkg(), m.Name()); obj != nil {
			if o, ok := obj.(*types.Func); ok {
				m = o
			}
		}
	}
	if isIface(p.t) {
		v := f.load(p)
		sig := m.Type().(*types.Signature)
		if obj, _, _ := types.LookupFieldOrMethod(p.t, false, m.Pkg(), m.Name()); obj != nil {
			sig = obj.Type().(*types.Signature)
		}
		return ex{s: v.s, p: v.p, st: v.st, r: repIface}, f.c.methodCall(p.t, m, f.c.subst(sig, f.e).(*types.Signature))
	}
	name := f.c.fnRef(m, targs)
	rt := m.Type().(*types.Signature).Recv().Type()
	_, wantPtr := types.Unalias(rt).(*types.Pointer)
	_, havePtr := p.t.Underlying().(*types.Pointer)
	switch {
	case wantPtr && !havePtr:
		a := f.pointer(p)
		a.r = repPtr
		return a, name
	case !wantPtr && havePtr:
		v := f.load(p)
		el := p.t.Underlying().(*types.Pointer).Elem()
		return f.load(place{kind: atHeap, v: v, i: -1, r: f.c.elem(el), t: el}), name
	}
	return f.load(p), name
}

// methodOn is methodPlace for a receiver that is already Slop text.
func (f *fn) methodOn(recv string, t types.Type, m *types.Func, index []int) func(args []string) string {
	if f.scopes == nil {
		f.scopes = []map[string]bool{{}}
	}
	v, name := f.methodPlace(place{kind: asValue, v: ex{s: recv, p: pCmp, st: 1, r: f.c.rep(t)}, r: f.c.rep(t), t: t}, m, index, nil)
	return func(args []string) string {
		return name + "(" + strings.Join(append([]string{v.s}, args...), ",") + ")"
	}
}

// funcValue makes a function that captures nothing into a value. That is the
// address of a global word that has the function's number from the start.
func (f *fn) funcValue(e ast.Expr) ex {
	sig, _ := f.typeOf(e).(*types.Signature)
	name, ok := f.funcName(e)
	key := name
	call := func(args []string) string { return name + "(" + strings.Join(args, ",") + ")" }
	if x, is := ast.Unparen(e).(*ast.SelectorExpr); !ok && is && f.q.Info.Selections[x] != nil {
		// (*T).m for a method of T, or a method that T gets from a field.
		t := f.typeOf(x.X)
		o, index, _ := types.LookupFieldOrMethod(t, true, f.q.Info.Selections[x].Obj().Pkg(), x.Sel.Name)
		name, key, ok = f.c.shortType(t)+"_"+x.Sel.Name, f.c.key(t)+"."+x.Sel.Name, true
		call = func(args []string) string { return f.methodOn(args[0], t, o.(*types.Func), index)(args[1:]) }
	}
	if !ok || sig == nil {
		return atom(f.trapValue(e, "function value %T", e), 2, repPtr)
	}
	ps, res := f.c.sigReps(sig)
	key = "value:" + key + callKey(ps, res)
	id, ok := f.c.valueIDs[key]
	if !ok {
		var args []string
		for i := range ps {
			args = append(args, fmt.Sprintf("a%d", i))
		}
		id = f.c.addClosure(ps, res, call(args))
		f.c.valueIDs[key] = id
	}
	n := f.c.helper(fmt.Sprintf("closure:%d", id), "fn_"+name, func(n string) string {
		at := f.c.globalNext
		f.c.globalNext++
		f.c.plainFns[id] = at
		return fmt.Sprintf("fn %s()->usize !{} = %d", n, at)
	})
	return atom(n+"()", 0, repPtr)
}

// funcName finds the function an expression names, with its type arguments.
func (f *fn) funcName(e ast.Expr) (string, bool) {
	var id *ast.Ident
	switch x := e.(type) {
	case *ast.ParenExpr:
		return f.funcName(x.X)
	case *ast.Ident:
		id = x
	case *ast.SelectorExpr:
		if s := f.q.Info.Selections[x]; s != nil {
			if s.Kind() == types.MethodExpr {
				t := f.typeOf(x.X)
				if isIface(t) {
					m := s.Obj().(*types.Func)
					return f.c.methodCall(t, m, m.Type().(*types.Signature)), true
				}
				obj, ix, _ := types.LookupFieldOrMethod(t, true, s.Obj().Pkg(), s.Obj().Name())
				if m, ok := obj.(*types.Func); ok && len(ix) == 1 {
					rt := m.Type().(*types.Signature).Recv().Type()
					_, a := types.Unalias(rt).(*types.Pointer)
					_, b := t.Underlying().(*types.Pointer)
					if a == b {
						return f.c.fnRef(m, f.targs(x.Sel)), true
					}
				}
				return "", false
			}
			return "", false
		}
		id = x.Sel
	case *ast.IndexExpr:
		return f.funcName(x.X)
	case *ast.IndexListExpr:
		return f.funcName(x.X)
	default:
		return "", false
	}
	fo, ok := f.q.Info.Uses[id].(*types.Func)
	if !ok {
		return "", false
	}
	return f.c.fnRef(fo, f.targs(id)), true
}

func (f *fn) index(e *ast.IndexExpr) ex {
	if tv, ok := f.q.Info.Types[e.X]; ok && !tv.IsType() {
		if _, isFn := tv.Type.Underlying().(*types.Signature); isFn {
			return f.funcValue(e)
		}
	}
	if isText(f.typeOf(e.X)) {
		v := f.operands(func() ex { return f.expr(e.X) }, func() ex { return f.indexValue(e.Index) })
		i := "usize(" + v[1].s + ")"
		if v[1].lit {
			i = v[1].s
		}
		if isName(v[0].s) {
			return ex{s: v[0].s + "[" + i + "]", p: pAtom, st: worst(v...), r: f.c.rep(types.Typ[types.Uint8])}
		}
		return ex{s: "byte_of(" + v[0].s + "," + v[1].s + ")", p: pAtom, st: worst(v...), r: f.c.rep(types.Typ[types.Uint8])}
	}
	return f.load(f.place(e))
}

func (f *fn) slice(e *ast.SliceExpr) ex {
	t := f.typeOf(e.X)
	opt := func(x ast.Expr) func() ex {
		return func() ex {
			if x == nil {
				return ex{s: "0", p: pAtom, lit: true, r: f.c.rep(types.Typ[types.Int])}
			}
			return f.indexValue(x)
		}
	}
	if isText(t) {
		v := f.operands(func() ex { return f.expr(e.X) }, opt(e.Low), opt(e.High))
		if e.High == nil {
			return ex{s: "cut_from(" + v[0].s + "," + v[1].s + ")", p: pAtom, st: worst(v...), r: repText}
		}
		return ex{s: "cut(" + v[0].s + "," + v[1].s + "," + v[2].s + ")", p: pAtom, st: worst(v...), r: repText}
	}
	var size int
	base := func() ex { return f.expr(e.X) }
	switch u := t.Underlying().(type) {
	case *types.Slice:
		size = f.c.rep(u.Elem()).size
	case *types.Array:
		size = f.c.rep(u.Elem()).size
		base = func() ex {
			a := f.address(f.place(e.X))
			return ex{s: fmt.Sprintf("Slice(%s,%d,%d)", f.c.elem(u.Elem()).first(a.at(pMul)), u.Len(), u.Len()), p: pAtom, st: a.st, r: repSlice}
		}
	case *types.Pointer:
		a := u.Elem().Underlying().(*types.Array)
		size = f.c.rep(a.Elem()).size
		base = func() ex {
			p := f.expr(e.X)
			check := f.c.helper("not nil", "not_nil", func(name string) string {
				return "fn " + name + "(p:usize)->usize !{} = {\n  assert(p!=0,\"nil pointer to an array\")\n  p\n}"
			})
			return ex{s: fmt.Sprintf("Slice(%s,%d,%d)", f.c.elem(a.Elem()).first(check+"("+p.s+")"), a.Len(), a.Len()), p: pAtom, st: p.st, r: repSlice}
		}
	}
	v := f.operands(base, opt(e.Low), opt(e.High), opt(e.Max))
	switch {
	case e.Max != nil:
		return ex{s: fmt.Sprintf("part_max(%s,%s,%s,%s,%d)", v[0].s, v[1].s, v[2].s, v[3].s, size), p: pAtom, st: max(1, worst(v...)), r: repSlice}
	case e.High == nil && e.Low == nil:
		return v[0]
	case e.High == nil:
		return ex{s: fmt.Sprintf("part_from(%s,%s,%d)", v[0].s, v[1].s, size), p: pAtom, st: worst(v...), r: repSlice}
	}
	return ex{s: fmt.Sprintf("part(%s,%s,%s,%d)", v[0].s, v[1].s, v[2].s, size), p: pAtom, st: worst(v...), r: repSlice}
}

func (f *fn) unary(e *ast.UnaryExpr) ex {
	switch e.Op {
	case token.AND:
		x := ast.Unparen(e.X)
		if cl, ok := x.(*ast.CompositeLit); ok {
			return f.newComposite(cl, f.typeOf(cl))
		}
		a := f.pointer(f.place(x))
		return a
	case token.NOT:
		v := f.cond(e.X)
		return ex{s: "!" + v.at(pUn), p: pUn, st: v.st, r: repBool}
	case token.ADD:
		return f.expr(e.X)
	case token.SUB:
		v := f.expr(e.X)
		if v.r.k == kReal || v.lit && v.r.signed {
			return ex{s: "-" + v.at(pAtom), p: pUn, st: v.st, r: v.r}
		}
		return ex{s: "0 -% " + v.at(pMul), p: pAdd, st: v.st, r: v.r}
	case token.ARROW:
		if r := f.c.rep(f.typeOf(e)); !types.Identical(f.typeOf(e), f.typeOf(e.X).Underlying().(*types.Chan).Elem()) {
			break // v, ok := <-c
		} else {
			at := f.fresh("taken")
			f.line("let %s=channel_take(%s,%d)", at, f.expr(e.X).s, r.size)
			if r.k == kArray {
				return ex{s: fmt.Sprintf("copied(%s,%d)", at, r.size), p: pAtom, st: 2, r: r, fresh: true}
			}
			return f.spill(ex{s: f.c.load(r, at), p: pAtom, st: 1, r: r}, "value")
		}
	case token.XOR:
		v := f.expr(e.X)
		return ex{s: "~" + v.at(pAtom), p: pUn, st: v.st, r: v.r}
	}
	return atom(f.trapValue(e, "operator %s", e.Op), 2, f.c.rep(f.typeOf(e)))
}

func (f *fn) cond(e ast.Expr) ex { return f.expr(e) }

// lazy joins two conditions with && or ||. The statements that the second one
// needs only run when the first leaves the question open.
func (f *fn) lazy(and bool, a ex, y func() ex) ex {
	var b ex
	n := f.fresh("both")
	lines, _ := f.sub(func() { b = y() })
	if len(lines) == 0 {
		delete(f.scopes[len(f.scopes)-1], n)
		if and {
			return ex{s: a.at(pLand) + " && " + b.at(pLand), p: pLand, st: worst(a, b), r: repBool}
		}
		return ex{s: a.at(pLor) + " || " + b.at(pLor), p: pLor, st: worst(a, b), r: repBool}
	}
	f.line("let mut %s=%s", n, a.s)
	if and {
		f.line("if %s {", n)
	} else {
		f.line("if !%s {", n)
	}
	f.out = append(f.out, lines...)
	f.line("  %s=%s", n, b.s)
	f.line("}")
	return atom(n, 1, repBool)
}

func (f *fn) binary(e *ast.BinaryExpr) ex {
	switch e.Op {
	case token.LAND, token.LOR:
		return f.lazy(e.Op == token.LAND, f.cond(e.X), func() ex { return f.cond(e.Y) })
	case token.EQL, token.NEQ:
		return f.equal(e)
	case token.LSS, token.GTR, token.LEQ, token.GEQ:
		v := f.operands(func() ex { return f.expr(e.X) }, func() ex { return f.expr(e.Y) })
		if v[0].r.k == kText {
			s := map[token.Token]string{token.LSS: "==0", token.GTR: "==2", token.LEQ: "!=2", token.GEQ: "!=0"}[e.Op]
			return ex{s: "compare_bytes(" + v[0].s + "," + v[1].s + ")" + s, p: pCmp, st: worst(v...), r: repBool}
		}
		if v[0].lit {
			v[0] = f.typed(v[0])
		}
		return ex{s: v[0].at(pCmp+1) + e.Op.String() + v[1].at(pCmp+1), p: pCmp, st: worst(v...), r: repBool}
	}
	v := f.operands(func() ex { return f.expr(e.X) }, func() ex { return f.right(e.Op, e.Y) })
	return f.single(f.arith(e, e.Op, v[0], v[1]), f.typeOf(e))
}

// single rounds a result that is a float32.
func (f *fn) single(v ex, t types.Type) ex {
	if isSingle(t) {
		return ex{s: "single(" + v.s + ")", p: pAtom, st: v.st, r: v.r}
	}
	return v
}

func isSingle(t types.Type) bool {
	b, ok := t.Underlying().(*types.Basic)
	return ok && b.Kind() == types.Float32
}

func (f *fn) arith(n ast.Node, op token.Token, a, b ex) ex {
	st := worst(a, b)
	r := a.r
	if op == token.SHL || op == token.SHR {
		if b.lit {
			if a.lit {
				a = f.typed(a)
			}
			k, _ := strconv.Atoi(b.s)
			if op == token.SHR && r.signed {
				k = min(k, r.bits-1) // Only the sign is left.
			}
			if k < r.bits {
				return ex{s: a.at(pShl) + map[token.Token]string{token.SHL: "<<", token.SHR: ">>"}[op] + fmt.Sprint(k), p: pShl, st: st, r: r}
			}
			f.discard(a)
			return f.typed(ex{s: "0", p: pAtom, lit: true, r: r})
		}
		dir := map[token.Token]string{token.SHL: "shl", token.SHR: "shr"}[op]
		if b.r.signed {
			b = f.toInt(b, f.c.rep(types.Typ[types.Int]))
			b.s = f.c.helper("shift count", "shift_count", func(n string) string {
				return "fn " + n + "(n:isize)->usize !{} = {\n  assert(n>=0,\"negative shift amount\")\n  usize(n)\n}"
			}) + "(" + b.s + ")"
		} else {
			b = f.toInt(b, f.c.rep(types.Typ[types.Uint]))
		}
		return ex{s: f.c.shifter(dir, r) + "(" + a.s + "," + b.s + ")", p: pAtom, st: st, r: r}
	}
	if a.lit && !b.lit {
		r = b.r
		a.r = r
		if op != token.ADD && op != token.MUL && op != token.AND && op != token.OR {
			a = f.typed(a)
		}
	}
	if r.k == kText && op == token.ADD {
		return ex{s: "join_two(" + a.s + "," + b.s + ")", p: pAtom, st: st, r: r}
	}
	if a.lit {
		a = f.typed(a)
	}
	wrap := ""
	if r.k == kInt {
		wrap = "%"
	}
	sp := ""
	if wrap != "" {
		sp = " "
	}
	switch op {
	case token.ADD, token.SUB:
		return ex{s: a.at(pAdd) + sp + op.String() + wrap + sp + b.at(pAdd+1), p: pAdd, st: st, r: r}
	case token.MUL:
		return ex{s: a.at(pMul) + sp + "*" + wrap + sp + b.at(pMul+1), p: pMul, st: st, r: r}
	case token.QUO, token.REM:
		if r.k == kReal && !b.lit {
			return ex{s: "real_div(" + a.s + "," + b.s + ")", p: pAtom, st: st, r: r}
		}
		if r.k == kInt && r.signed && (!b.lit || strings.Contains(b.s, "-")) {
			return ex{s: f.c.divider(op, r) + "(" + a.s + "," + b.s + ")", p: pAtom, st: st, r: r}
		}
		return ex{s: a.at(pMul) + map[token.Token]string{token.QUO: "/", token.REM: " % "}[op] + b.at(pMul+1), p: pMul, st: st, r: r}
	case token.AND:
		return ex{s: a.at(pAnd) + " & " + b.at(pAnd+1), p: pAnd, st: st, r: r}
	case token.OR:
		return ex{s: a.at(pOr) + " | " + b.at(pOr+1), p: pOr, st: st, r: r}
	case token.XOR:
		return ex{s: a.at(pXor) + " ^ " + b.at(pXor+1), p: pXor, st: st, r: r}
	case token.AND_NOT:
		if b.lit {
			b = f.typed(b)
		}
		return ex{s: a.at(pAnd) + " & ~" + b.at(pAtom), p: pAnd, st: st, r: r}
	}
	f.bad(n, "operator %s", op)
	return a
}

// divider divides signed numbers. The smallest one stays as it is when it's
// divided by -1, because its opposite doesn't fit.
func (c *ctx) divider(op token.Token, r *rep) string {
	want, minus, other := "quotient", "0 -% a", "a/b"
	if op == token.REM {
		want, minus, other = "remainder", "0", "a % b"
	}
	return c.helper(want+":"+r.name, want+"_"+r.sfx, func(name string) string {
		return fmt.Sprintf("fn %s(a b:%s)->%s !{} = if b==-1 then %s else %s", name, r.name, r.name, minus, other)
	})
}

func (c *ctx) shifter(dir string, r *rep) string {
	return c.helper(dir+":"+r.name, dir+"_"+r.sfx, func(name string) string {
		op := "<<"
		over := "0"
		if dir == "shr" {
			op = ">>"
			if r.signed {
				over = "if x<0 then -1 else 0"
			}
		}
		return fmt.Sprintf("fn %s(x:%s,n:usize)->%s !{} = if n<%d then x%sn else %s", name, r.name, r.name, r.bits, op, over)
	})
}

func (f *fn) equal(e *ast.BinaryExpr) ex {
	wrap := func(s string, st int) ex {
		return ex{s: s, p: pCmp, st: st, r: repBool}
	}
	op := e.Op.String()
	for _, xy := range [][2]ast.Expr{{e.X, e.Y}, {e.Y, e.X}} {
		if f.isNil(xy[1]) {
			v := f.expr(xy[0])
			switch v.r.k {
			case kSlice:
				return wrap(v.at(pAtom)+".at"+op+"0", v.st)
			case kIface:
				return wrap(v.at(pAtom)+".t"+op+"0", v.st)
			}
			return wrap(v.at(pCmp+1)+op+"0", v.st)
		}
	}
	xt, yt := f.typeOf(e.X), f.typeOf(e.Y)
	t := xt
	if isIface(yt) && !isIface(xt) {
		t = yt
	}
	look := f.to
	if !f.q.calls(e) {
		look = f.seen
	}
	v := f.operands(func() ex { return look(e.X, t) }, func() ex { return look(e.Y, t) })
	if v[0].lit {
		v[0], v[1] = v[1], v[0]
		if v[0].lit {
			v[0] = f.typed(v[0])
		}
	}
	return f.compare(xt, yt, v[0], v[1], op)
}

// seen is to for a value that is only looked at. The arrays in a struct stay in
// place then, so nothing may change them before that.
func (f *fn) seen(e ast.Expr, t types.Type) ex {
	from := f.typeOf(e)
	r := f.c.rep(from)
	if r.k != kStruct || !r.holdsArray() || isIface(t) {
		return f.to(e, t)
	}
	p := f.place(e)
	if p.kind != atHeap {
		return f.convert(f.load(p), from, t)
	}
	return f.convert(ex{s: f.c.peek(r, f.address(p).s), p: pAtom, st: max(1, p.v.st), r: r}, from, t)
}

// compare tests two values after any conversion to an interface.
func (f *fn) compare(xt, yt types.Type, x, y ex, op string) ex {
	t := xt
	if isIface(yt) {
		t = yt
	}
	r, st := f.c.rep(t), worst(x, y)
	if !r.plain() && !f.c.rep(xt).scalar() && !f.c.rep(yt).scalar() {
		s := f.c.same(r, x.s, y.s)
		if op == "!=" {
			s = "!" + s
		}
		return ex{s: s, p: pUn, st: max(1, st), r: repBool}
	}
	p := pCmp + 1
	if r.k == kBool {
		p = pAtom // Comparisons do not chain.
	}
	return ex{s: x.at(p) + op + y.at(p), p: pCmp, st: st, r: repBool}
}

func (f *fn) assert(e *ast.TypeAssertExpr, ok bool) ex {
	t := f.typeOf(e)
	if tv, has := f.q.Info.Types[e.Type]; has {
		t = f.c.subst(tv.Type, f.e)
	}
	v := f.expr(e.X)
	return f.assertTo(v, t, ok)
}

func (f *fn) assertTo(v ex, t types.Type, ok bool) ex {
	c := f.c
	r := c.rep(t)
	test := ""
	key := c.key(t)
	if isIface(t) {
		test = c.assertName(t) + "(x.t)"
	} else {
		test = "x.t==" + c.typeNumber(t)
	}
	val := func() string {
		if isIface(t) {
			return "x"
		}
		return c.unbox(r, "x.v")
	}
	if ok {
		res := c.pack([]*rep{r, repBool})
		n := c.helper("try:"+key, "try_"+c.shortType(t), func(name string) string {
			tn := c.typeName(res)
			return "fn " + name + "(self:G,x:Any)->" + tn + " = if " + test + " then " + tn + "(" + val() + ",true) else " + tn + "(" + c.zero(r) + ",false)"
		})
		return ex{s: n + "(" + v.s + ")", p: pAtom, st: max(v.st, 1), r: res}
	}
	n := c.helper("as:"+key, "as_"+c.shortType(t), func(name string) string {
		return "fn " + name + "(self:G,x:Any)->" + c.typeName(r) + " = {\n  if !(" + test + ") { trap(\"wrong type in an interface\") }\n  " + val() + "\n}"
	})
	return ex{s: n + "(" + v.s + ")", p: pAtom, st: max(v.st, 1), r: r}
}
