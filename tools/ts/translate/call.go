package main

import (
	"fmt"
	"go/ast"
	"go/constant"
	"go/token"
	"go/types"
	"sort"
	"strings"
)

func (f *fn) call(e *ast.CallExpr) ex {
	fun := ast.Unparen(e.Fun)
	if tv, ok := f.q.Info.Types[fun]; ok && tv.IsType() {
		return f.conversion(e.Args[0], f.c.subst(tv.Type, f.e))
	}
	var bid *ast.Ident
	switch x := fun.(type) {
	case *ast.Ident:
		bid = x
	case *ast.SelectorExpr:
		bid = x.Sel
	}
	if bid != nil {
		if b, ok := f.q.Info.Uses[bid].(*types.Builtin); ok {
			return f.builtin(e, b.Name())
		}
	}
	sig, ok := f.typeOf(e.Fun).Underlying().(*types.Signature)
	if !ok {
		panic(unknown{e.Pos(), types.ExprString(e.Fun)})
	}
	res := f.c.tupleRep(sig.Results())
	// The receiver or the function value comes first, then the arguments.
	name := ""
	var first func() ex
	// x.method[T](…) is still a method call.
	switch x := fun.(type) {
	case *ast.IndexExpr:
		if s, ok := x.X.(*ast.SelectorExpr); ok && f.q.Info.Selections[s] != nil && f.q.Info.Selections[s].Kind() == types.MethodVal {
			fun = s
		}
	case *ast.IndexListExpr:
		if s, ok := x.X.(*ast.SelectorExpr); ok && f.q.Info.Selections[s] != nil && f.q.Info.Selections[s].Kind() == types.MethodVal {
			fun = s
		}
	}
	if s, ok := fun.(*ast.SelectorExpr); ok && f.q.Info.Selections[s] != nil && f.q.Info.Selections[s].Kind() == types.MethodVal {
		first = func() ex {
			v, n := f.receiver(s)
			name = n
			return v
		}
	} else if n, ok := f.funcName(fun); ok {
		name = n
	} else {
		ps, r := f.c.sigReps(sig)
		name = f.c.dispatcher(ps, r)
		first = func() ex { return f.expr(fun) }
	}
	fs := []func() ex{}
	if first != nil {
		fs = append(fs, first)
	}
	fs = append(fs, f.arguments(e, sig, e.Lparen)...)
	v := f.operands(fs...)
	var args []string
	for _, a := range v {
		if a.s != "" {
			args = append(args, a.s)
		}
	}
	// A call that spreads several results fills its arguments late.
	return f.checked(e, ex{s: name + "(" + strings.Join(args, ",") + ")", p: pAtom, st: 2, r: res})
}

// arguments evaluates what a call passes. Extra arguments go in a list, which
// can live in the frame if Go says so for that place.
func (f *fn) arguments(e *ast.CallExpr, sig *types.Signature, list token.Pos) []func() ex {
	n := sig.Params().Len()
	var fs []func() ex
	if len(e.Args) == 1 && (n > 1 || sig.Variadic()) {
		if tup, ok := f.typeOf(e.Args[0]).(*types.Tuple); ok {
			var t ex
			get := func(i int) ex {
				if i == 0 {
					t = f.spill(f.expr(e.Args[0]), "r")
				}
				return atom(t.s+"."+string(rune('a'+i)), 0, f.c.rep(tup.At(i).Type()))
			}
			fixed := n
			if sig.Variadic() {
				fixed--
			}
			for i := 0; i < fixed; i++ {
				fs = append(fs, func() ex { return f.convert(get(i), tup.At(i).Type(), sig.Params().At(i).Type()) })
			}
			if sig.Variadic() {
				et := sig.Params().At(n - 1).Type().(*types.Slice).Elem()
				fs = append(fs, func() ex {
					var vs []ex
					for i := fixed; i < tup.Len(); i++ {
						vs = append(vs, f.convert(get(i), tup.At(i).Type(), et))
					}
					return f.list(vs, f.c.elem(et), list)
				})
			}
			return fs
		}
	}
	for i := 0; i < n; i++ {
		pt := sig.Params().At(i).Type()
		if sig.Variadic() && i == n-1 && !e.Ellipsis.IsValid() {
			et := pt.Underlying().(*types.Slice).Elem()
			fs = append(fs, func() ex {
				var gs []func() ex
				for _, a := range e.Args[i:] {
					gs = append(gs, func() ex { return f.to(a, et) })
				}
				if len(gs) == 0 {
					return atom("Slice(0,0,0)", 0, repSlice)
				}
				return f.list(f.operands(gs...), f.c.elem(et), list)
			})
			break
		}
		if i >= len(e.Args) {
			break
		}
		a := e.Args[i]
		fs = append(fs, func() ex { return f.to(a, pt) })
	}
	return fs
}

// list builds a slice from its elements, for the literal or call at a place.
func (f *fn) list(vs []ex, r *rep, at token.Pos) ex {
	n := len(vs)
	if n == 0 {
		return atom("Slice(1,0,0)", 0, repSlice)
	}
	if r.size == 0 {
		for _, v := range vs {
			f.discard(v)
		}
		return atom(fmt.Sprintf("Slice(1,%d,%d)", n, n), 0, repSlice)
	}
	framed := !r.holdsArray() && f.inFrame(at)
	if n <= 6 {
		kind, param, start := "", "", fmt.Sprintf("  let p=alloc(%d)\n", r.words(n))
		if framed {
			kind, param, start = "_at", ",p:usize", ""
		}
		name := f.c.helper(fmt.Sprintf("list%s:%s:%d", kind, r.sfx, n), fmt.Sprintf("list%d_%s%s", n, r.sfx, kind), func(name string) string {
			var b, s strings.Builder
			for i := 0; i < n; i++ {
				fmt.Fprintf(&b, ",a%d:%s", i, f.c.typeName(r))
				s.WriteString("  " + f.c.store(r, plus(r.first("p"), i*r.size), fmt.Sprintf("a%d", i)) + "\n")
			}
			return fmt.Sprintf("fn %s(self:G%s)->Slice = {\n%s%s  Slice(%s,%d,%d)\n}", name, param+b.String(), start, s.String(), r.first("p"), n, n)
		})
		var args []string
		if framed {
			args = append(args, f.spot(r.words(n)))
		}
		for _, v := range vs {
			args = append(args, v.s)
		}
		return ex{s: name + "(" + strings.Join(args, ",") + ")", p: pAtom, st: 2, r: repSlice}
	}
	l := f.fresh("list")
	if framed {
		f.line("let %s=clear_frame(%s,%d)", l, f.spot(r.words(n)), r.words(n))
	} else {
		f.line("let %s=alloc(%d)", l, r.words(n))
	}
	for i, v := range vs {
		if !v.zero {
			f.stmtLine(f.c.store(r, plus(r.first(l), i*r.size), v.s))
		}
	}
	return atom(fmt.Sprintf("Slice(%s,%d,%d)", r.first(l), n, n), 0, repSlice)
}

func (f *fn) builtin(e *ast.CallExpr, name string) ex {
	c := f.c
	intR := c.rep(types.Typ[types.Int])
	arg := func(i int) func() ex { return func() ex { return f.expr(e.Args[i]) } }
	switch name {
	case "len", "cap":
		v := f.expr(e.Args[0])
		t := f.typeOf(e.Args[0]).Underlying()
		switch u := t.(type) {
		case *types.Basic:
			return ex{s: "isize(" + v.at(pAtom) + ".len)", p: pAtom, st: v.st, r: intR}
		case *types.Slice:
			return ex{s: v.at(pAtom) + "." + name, p: pAtom, st: v.st, r: intR}
		case *types.Map:
			return ex{s: "map_size(" + v.s + ")", p: pAtom, st: max(1, v.st), r: intR}
		case *types.Array:
			f.discard(v)
			return ex{s: fmt.Sprint(u.Len()), p: pAtom, r: intR, lit: true}
		case *types.Pointer:
			f.discard(v)
			return ex{s: fmt.Sprint(u.Elem().Underlying().(*types.Array).Len()), p: pAtom, r: intR, lit: true}
		}
	case "append":
		st := f.typeOf(e).Underlying().(*types.Slice)
		r := c.elem(st.Elem())
		if len(e.Args) == 1 {
			return f.to(e.Args[0], f.typeOf(e))
		}
		if e.Ellipsis.IsValid() {
			if m, ok := ast.Unparen(e.Args[1]).(*ast.CallExpr); ok && len(m.Args) == 2 {
				if id, ok := ast.Unparen(m.Fun).(*ast.Ident); ok && id.Name == "make" {
					if _, ok := f.q.Info.Uses[id].(*types.Builtin); ok {
						v := f.operands(func() ex { return f.to(e.Args[0], f.typeOf(e)) }, func() ex {
							return f.toInt(f.typed(f.expr(m.Args[1])), c.rep(types.Typ[types.Int]))
						})
						if r == repByte {
							return ex{s: fmt.Sprintf("append_zero_bytes(%s,%s)", v[0].s, v[1].s), p: pAtom, st: 2, r: repSlice}
						}
						return ex{s: fmt.Sprintf("append_zero(%s,%s,%d)", v[0].s, v[1].s, r.size), p: pAtom, st: 2, r: repSlice}
					}
				}
			}
			text := isText(f.typeOf(e.Args[1]))
			v := f.operands(func() ex { return f.to(e.Args[0], f.typeOf(e)) }, func() ex {
				if text {
					return f.expr(e.Args[1])
				}
				return f.to(e.Args[1], f.typeOf(e))
			})
			if text {
				return ex{s: "append_text(" + v[0].s + "," + v[1].s + ")", p: pAtom, st: 2, r: repSlice}
			}
			if r == repByte {
				return ex{s: fmt.Sprintf("append_bytes(%s,%s)", v[0].s, v[1].s), p: pAtom, st: 2, r: repSlice}
			}
			return ex{s: fmt.Sprintf("append_all(%s,%s,%d)", v[0].s, v[1].s, r.size), p: pAtom, st: 2, r: repSlice}
		}
		fs := []func() ex{func() ex { return f.to(e.Args[0], f.typeOf(e)) }}
		for i, a := range e.Args[1:] {
			fs = append(fs, func() ex {
				v := f.to(a, st.Elem())
				if i > 0 {
					// append(list[:i], x, list[i]) reads the last value before it writes x.
					v = f.hold(v)
				}
				return v
			})
		}
		v := f.operands(fs...)
		n := "append_byte" // The runtime has this one.
		if r != repByte || len(v) > 2 {
			n = f.appender(r, len(v)-1)
		}
		return ex{s: n + "(" + joinEx(v) + ")", p: pAtom, st: 2, r: repSlice}
	case "copy":
		if isText(f.typeOf(e.Args[1])) {
			v := f.operands(arg(0), arg(1))
			return ex{s: "copy_text(" + v[0].s + "," + v[1].s + ")", p: pAtom, st: 2, r: intR}
		}
		v := f.operands(arg(0), arg(1))
		r := c.rep(f.typeOf(e.Args[0]).Underlying().(*types.Slice).Elem())
		if isByte(f.typeOf(e.Args[0]).Underlying().(*types.Slice).Elem()) {
			return ex{s: fmt.Sprintf("copy_byte_slice(%s,%s)", v[0].s, v[1].s), p: pAtom, st: 2, r: intR}
		}
		return ex{s: fmt.Sprintf("copy_slice(%s,%s,%d)", v[0].s, v[1].s, r.size), p: pAtom, st: 2, r: intR}
	case "make":
		t := f.typeOf(e)
		switch u := t.Underlying().(type) {
		case *types.Slice:
			r := c.rep(u.Elem())
			fs := []func() ex{func() ex { return f.indexValue(e.Args[1]) }}
			if len(e.Args) > 2 {
				fs = append(fs, func() ex { return f.indexValue(e.Args[2]) })
			}
			v := f.operands(fs...)
			if isByte(u.Elem()) {
				if len(v) == 1 {
					return ex{s: "make_byte_list(" + v[0].s + ")", p: pAtom, st: 2, r: repSlice}
				}
				return ex{s: "make_bytes(" + v[0].s + "," + v[1].s + ")", p: pAtom, st: 2, r: repSlice}
			}
			if len(v) == 1 {
				v = append(v, v[0])
				if v[0].st > 0 {
					return ex{s: fmt.Sprintf("make_list(%s,%d)", v[0].s, r.size), p: pAtom, st: 2, r: repSlice}
				}
			}
			return ex{s: fmt.Sprintf("make_slice(%s,%s,%d)", v[0].s, v[1].s, r.size), p: pAtom, st: 2, r: repSlice}
		case *types.Map:
			if len(e.Args) > 1 {
				f.discard(f.expr(e.Args[1]))
			}
			return f.newMap(u)
		case *types.Chan:
			if len(e.Args) > 1 {
				f.discard(f.expr(e.Args[1]))
			}
			return ex{s: "new_channel()", p: pAtom, st: 2, r: repPtr}
		}
	case "close":
		return ex{s: "close_channel(" + f.expr(e.Args[0]).s + ")", p: pAtom, st: 2, r: repUnit}
	case "new":
		if tv := f.q.Info.Types[e.Args[0]]; !tv.IsType() {
			// new(x) copies a value.
			t := f.typeOf(e).Underlying().(*types.Pointer).Elem()
			r := c.rep(t)
			v := f.to(e.Args[0], t)
			return ex{s: c.elem(t).first(c.boxer(r) + "(" + v.s + ")"), p: pMul, st: 2, r: repPtr}
		}
		r := c.elem(f.typeOf(e.Args[0]))
		return ex{s: r.first(fmt.Sprintf("alloc(%d)", max(1, r.size))), p: pMul, st: 2, r: repPtr}
	case "delete", "clear":
		v := f.operands(f.removed(e)...)
		if v[0].st == 2 {
			v[0] = f.spill(v[0], "from")
		}
		return ex{s: f.remove(e, v), p: pAtom, st: 2, r: repUnit}
	case "panic":
		v := f.expr(e.Args[0])
		if v.r == nil || v.r.k != kText {
			f.discard(v)
			v = atom(`"panic"`, 0, repText)
		}
		return ex{s: "stop(" + v.s + ")", p: pAtom, st: 2, r: repUnit}
	case "recover":
		if c.throwing != nil {
			return ex{s: "recovered()", p: pAtom, st: 2, r: repIface}
		}
		return atom("Any(0,0)", 0, repIface)
	case "min", "max":
		r := c.rep(f.typeOf(e))
		var fs []func() ex
		for i := range e.Args {
			fs = append(fs, func() ex {
				v := arg(i)()
				return v
			})
		}
		v := f.operands(fs...)
		n := c.helper(name+":"+r.sfx, name+"_"+r.sfx, func(n string) string {
			test := map[string]string{"min": "a<b", "max": "a>b"}[name]
			if r.k == kText {
				test = map[string]string{"min": "compare_bytes(a,b)==0", "max": "compare_bytes(a,b)==2"}[name]
			}
			if r.k == kReal {
				// Equal values differ at most in the sign of a zero, and a sum keeps a NaN.
				less, op := "<", "|"
				if name == "max" {
					less, op = ">", "&"
				}
				return fmt.Sprintf("fn %s(a b:f64)->f64 !{} =\n  if a%sb then a\n  else if b%sa then b\n  else if a==b then word_f64(f64_word(a)%sf64_word(b))\n  else a+b", n, less, less, op)
			}
			return "fn " + n + "(a b:" + r.name + ")->" + r.name + " !{} = if " + test + " then a else b"
		})
		best := v[0]
		for _, x := range v[1:] {
			best = f.shallow(ex{s: n + "(" + best.s + "," + x.s + ")", p: pAtom, st: worst(v...), r: r})
		}
		return best
	case "print", "println":
		var fs []func() ex
		for i := range e.Args {
			fs = append(fs, func() ex { return f.spill(arg(i)(), "shown") })
		}
		f.print(e, name, f.operands(fs...), f.line)
		return ex{s: "()", p: pAtom, st: 0, r: repUnit}
	case "String": // unsafe.String(&b[0],n)
		v := f.operands(arg(0), func() ex { return f.indexValue(e.Args[1]) })
		n := c.helper("unsafe text", "unsafe_text", func(n string) string {
			return "fn " + n + "(self:G,p:usize,n:isize)->Bytes = {\n  assert(n>=0,\"unsafe.String: len out of range\")\n  text_from_bytes(Slice(p,n,n))\n}"
		})
		return ex{s: n + "(" + v[0].s + "," + v[1].s + ")", p: pAtom, st: 2, r: c.rep(types.Typ[types.String])}
	case "Sizeof":
		return ex{s: fmt.Sprint(types.SizesFor("gc", "amd64").Sizeof(f.typeOf(e.Args[0]))), p: pAtom, r: c.rep(types.Typ[types.Uintptr]), lit: true}
	}
	return atom(f.trapValue(e, "builtin %s", name), 2, c.rep(f.typeOf(e)))
}

// print writes the statements for a call of print or println.
func (f *fn) print(e *ast.CallExpr, name string, v []ex, line func(string, ...any)) {
	for i, v := range v {
		if i > 0 && name == "println" {
			line(`print_error(" ")`)
		}
		line("print_error(%s)", f.shown(f.typeOf(e.Args[i]), v))
	}
	if name == "println" {
		line(`print_error("\n")`)
	}
}

// shown gives the text that print writes for a value. Like fmt, it only names
// the type of one that isn't a number, text or a bool.
func (f *fn) shown(t types.Type, v ex) string {
	number := func(name string, as types.BasicKind, how string) string {
		o := f.c.p.pkgs["internal/strconv"].Types.Scope().Lookup(name).(*types.Func)
		return f.c.fnRef(o, nil) + "(" + f.toInt(v, f.c.rep(types.Typ[as])).s + "," + how + ")"
	}
	switch {
	case v.r.k == kText:
		return v.s
	case v.r.k == kBool:
		return "if " + v.s + ` then "true" else "false"`
	case v.r.k == kReal && isSingle(t):
		return number("FormatFloat", types.Float64, "103,-1,32")
	case v.r.k == kReal:
		return number("FormatFloat", types.Float64, "103,-1,64")
	case v.r.k == kInt && v.r.signed:
		return number("FormatInt", types.Int64, "10")
	case v.r.k == kInt:
		return number("FormatUint", types.Uint64, "10")
	}
	return quote("?" + f.c.spell(t, false))
}

// removed gives the operands of delete or clear.
func (f *fn) removed(e *ast.CallExpr) []func() ex {
	fs := []func() ex{func() ex { return f.expr(e.Args[0]) }}
	if len(e.Args) > 1 {
		key := f.typeOf(e.Args[0]).Underlying().(*types.Map).Key()
		fs = append(fs, func() ex { return f.to(e.Args[1], key) })
	}
	return fs
}

// remove writes the call for delete or clear.
func (f *fn) remove(e *ast.CallExpr, v []ex) string {
	switch u := f.typeOf(e.Args[0]).Underlying().(type) {
	case *types.Map:
		if len(v) > 1 {
			return "map_drop(" + v[0].s + "," + f.c.find(f.c.rep(u.Key()), v[0].s, v[1].s) + ")"
		}
		return "map_empty(" + v[0].s + ")"
	case *types.Slice:
		if isByte(u.Elem()) {
			return "clear_bytes(" + v[0].s + ")"
		}
		return fmt.Sprintf("clear_slice(%s,%d)", v[0].s, f.c.rep(u.Elem()).size)
	}
	return f.trapValue(e, "clear of %s", f.typeOf(e.Args[0]))
}

// appender adds some elements to a slice. It makes room for all of them first,
// because a slice that moves must leave its old place as it was.
func (f *fn) appender(r *rep, n int) string {
	c, want := f.c, "append_"+r.sfx
	if n > 1 {
		want += fmt.Sprintf("_%d", n)
	}
	return c.helper(fmt.Sprintf("append:%s:%d", r.sfx, n), want, func(name string) string {
		var ps, s strings.Builder
		grow, at := fmt.Sprintf("grown(s,%d,%d)", n, r.size), fmt.Sprintf("d.at+usize(s.len)*%d", r.size)
		if r == repByte {
			grow, at = fmt.Sprintf("grown_bytes(s,%d)", n), "d.at+usize(s.len)"
		}
		for i := 0; i < n; i++ {
			x := "x"
			if n > 1 {
				x += fmt.Sprint(i)
			}
			fmt.Fprintf(&ps, ",%s:%s", x, c.typeName(r))
			if put := c.store(r, plus(at, i*r.size), x); put != "" {
				s.WriteString("  " + put + "\n")
			}
		}
		return fmt.Sprintf("fn %s(self:G,s:Slice%s)->Slice = {\n  let d=%s\n%s  d\n}", name, ps.String(), grow, s.String())
	})
}

func (f *fn) newMap(u *types.Map) ex {
	kr, vr := f.c.rep(u.Key()), f.c.rep(u.Elem())
	return ex{s: fmt.Sprintf("new_map(%d,%d)", kr.size, vr.size), p: pAtom, st: 2, r: repPtr}
}

func isUnsafe(t types.Type) bool {
	b, ok := t.Underlying().(*types.Basic)
	return ok && b.Kind() == types.UnsafePointer
}

// pointsToWords says whether a type is a pointer to anything but a byte.
func pointsToWords(t types.Type) bool {
	p, ok := t.Underlying().(*types.Pointer)
	return ok && !isByte(p.Elem())
}

// mixesSingles says whether two pointers to the same place disagree about what's
// a float32. It has other bits in memory than in Go.
func (c *ctx) mixesSingles(a, b types.Type) bool {
	p, ok := a.Underlying().(*types.Pointer)
	q, both := b.Underlying().(*types.Pointer)
	if !ok || !both || !hasSingle(p.Elem()) && !hasSingle(q.Elem()) {
		return false
	}
	x, y := c.singles(p.Elem(), nil), c.singles(q.Elem(), nil)
	for i := range min(len(x), len(y)) {
		if x[i] != y[i] {
			return true
		}
	}
	return false
}

func hasSingle(t types.Type) bool {
	switch u := t.Underlying().(type) {
	case *types.Array:
		return hasSingle(u.Elem())
	case *types.Struct:
		for i := range u.NumFields() {
			if hasSingle(u.Field(i).Type()) {
				return true
			}
		}
	}
	return isSingle(t)
}

// singles says which of the first words of a type hold a float32. Eight bytes
// of an array share a word.
func (c *ctx) singles(t types.Type, out []bool) []bool {
	const enough = 64
	switch u := t.Underlying().(type) {
	case *types.Array:
		if isByte(u.Elem()) {
			break
		}
		for i := 0; i < int(u.Len()) && len(out) < enough; i++ {
			out = c.singles(u.Elem(), out)
		}
		return out
	case *types.Struct:
		for i := 0; i < u.NumFields() && len(out) < enough; i++ {
			out = c.singles(u.Field(i).Type(), out)
		}
		return out
	}
	for range min(c.rep(t).size, enough) {
		out = append(out, isSingle(t))
	}
	return out
}

func (f *fn) conversion(e ast.Expr, to types.Type) ex {
	c := f.c
	if f.isNil(e) {
		return f.zeroEx(to)
	}
	from := f.typeOf(e)
	if in, ok := ast.Unparen(e).(*ast.CallExpr); ok && isUnsafe(from) && f.q.Info.Types[in.Fun].IsType() {
		was := f.typeOf(in.Args[0])
		if c.mixesSingles(was, to) {
			return atom(f.trapValue(e, "the bits of a float32 through a pointer. Use math.Float32bits"), 2, c.rep(to))
		}
		if pointsToWords(was) && pointsToWords(to) {
			// (*T)(unsafe.Pointer(p)) only changes the type.
			v := f.expr(in.Args[0])
			v.r = c.rep(to)
			return v
		}
	}
	// An address that becomes a number is only compared, never read through.
	b, ok := to.Underlying().(*types.Basic)
	kept := f.asNumber
	f.asNumber = ok && b.Kind() == types.Uintptr
	v := f.expr(e)
	f.asNumber = kept
	fr, tr := c.rep(from), c.rep(to)
	if v.lit && v.r != nil {
		fr = v.r
	}
	if b, ok := to.Underlying().(*types.Basic); ok && b.Kind() == types.UnsafePointer {
		if p, ok := from.Underlying().(*types.Pointer); ok && c.rep(p.Elem()).k == kText && !f.asNumber {
			return atom(f.trapValue(e, "the inside of a string"), 2, tr)
		}
	}
	one := func(s string) ex { return ex{s: s + "(" + v.s + ")", p: pAtom, st: max(1, v.st), r: tr} }
	// An unsafe.Pointer counts bytes, so that adding to one works as in Go.
	if in, out := pointsToWords(from), pointsToWords(to); in && isUnsafe(to) {
		return ex{s: v.at(pMul) + "*8", p: pMul, st: v.st, r: tr}
	} else if out && isUnsafe(from) {
		return one("word_pointer")
	}
	if tr.k == kEmpty {
		f.discard(v)
		return atom("0", 0, tr)
	}
	if fr.k == kSlice && tr.k != kSlice {
		// A slice becomes a copy as an array, or a pointer to where it is.
		if a, ok := to.Underlying().(*types.Array); ok && isByte(a.Elem()) {
			return ex{s: fmt.Sprintf("array_of_bytes(%s,%d)", v.s, a.Len()), p: pAtom, st: 2, r: tr, fresh: true}
		} else if ok {
			return ex{s: fmt.Sprintf("array_in(%s,%d)", v.s, a.Len()), p: pAtom, st: max(1, v.st), r: tr}
		}
		if p, ok := to.Underlying().(*types.Pointer); ok {
			if a, ok := p.Elem().Underlying().(*types.Array); ok {
				at := fmt.Sprintf("array_in(%s,%d)", v.s, a.Len())
				if isByte(a.Elem()) && a.Len() > 0 {
					at = "word_pointer(" + at + ")"
				}
				return ex{s: at, p: pAtom, st: max(1, v.st), r: tr}
			}
		}
	}
	switch {
	case tr.k == kIface:
		return f.convert(v, from, to)
	case tr.k == kText:
		switch fr.k {
		case kInt:
			v = f.typed(v)
			if fr.bits > 32 || fr.bits == 32 && !fr.signed {
				// A number that is no character gives U+FFFD, as -1 does.
				v.s = c.helper("rune:"+fr.name, "rune_from_"+fr.sfx, func(n string) string {
					return "fn " + n + "(x:" + fr.name + ")->i32 !{} = if x>=0 && x<=1114111 then i32(x) else -1"
				}) + "(" + v.s + ")"
			} else {
				v = f.toInt(v, c.rep(types.Typ[types.Int32]))
			}
			return ex{s: "rune_text(" + v.s + ")", p: pAtom, st: v.st, r: tr}
		case kSlice:
			if c.rep(from.Underlying().(*types.Slice).Elem()).bits == 8 {
				return one("text_from_bytes")
			}
			return one("text_from_runes")
		}
		return v
	case tr.k == kSlice && fr.k == kText:
		if c.rep(to.Underlying().(*types.Slice).Elem()).bits == 8 {
			return one("bytes_from_text")
		}
		return one("runes_from_text")
	case tr.k == kInt && fr.k == kInt:
		v = f.typed(v)
		return f.toInt(v, tr)
	case tr.k == kInt && fr.k == kReal:
		by, whole := "real_int", types.Int
		if tr.bits < 32 || tr.bits == 32 && tr.signed {
			by = "real_short"
		} else if tr.bits == 64 && !tr.signed {
			by, whole = "real_word", types.Uint
		}
		return f.toInt(ex{s: by + "(" + v.s + ")", p: pAtom, st: v.st, r: c.rep(types.Typ[whole])}, tr)
	case tr.k == kReal && fr.k == kInt:
		v = f.typed(v)
		by, whole := "real", types.Uint
		if fr.signed {
			by, whole = "int_real", types.Int
		}
		if isSingle(to) {
			by = map[string]string{"real": "word_single", "int_real": "int_single"}[by]
		}
		return ex{s: by + "(" + f.toInt(v, c.rep(types.Typ[whole])).s + ")", p: pAtom, st: v.st, r: tr}
	case tr.k == kReal && fr.k == kReal && !isSingle(from):
		return f.single(v, to)
	case tr.k == kStruct:
		return f.recast(v, fr, tr)
	}
	v.r = tr
	return v
}

// fieldValues evaluates a struct literal's values in the order written. A key
// can name a field of an embedded struct, which then gets a record of its own.
func (f *fn) fieldValues(e *ast.CompositeLit, t types.Type) (index []int, vs []ex) {
	var fs []func() ex
	var paths [][]int
	nested := false
	for i, el := range e.Elts {
		path, x, ft := []int{i}, el, types.Type(nil)
		if kv, ok := el.(*ast.KeyValueExpr); ok {
			var o types.Object
			o, path, _ = types.LookupFieldOrMethod(t, true, f.q.Types, kv.Key.(*ast.Ident).Name)
			x, ft = kv.Value, o.Type()
		} else {
			ft = t.Underlying().(*types.Struct).Field(i).Type()
		}
		nested = nested || len(path) > 1
		paths = append(paths, path)
		fs = append(fs, func() ex { return f.element(x, ft) })
	}
	vs = f.operands(fs...)
	if nested {
		for i := range vs {
			vs[i] = f.spill(f.snapshot(vs[i]), "v")
		}
	}
	return f.gather(f.c.rep(t), paths, vs)
}

// gather joins the values that belong to the same embedded struct.
func (f *fn) gather(r *rep, paths [][]int, vs []ex) (index []int, out []ex) {
	done := map[int]bool{}
	for i, p := range paths {
		k := p[0]
		if len(p) > 1 && !done[k] {
			done[k] = true
			var in [][]int
			var xs []ex
			for j, q := range paths {
				if q[0] == k {
					in, xs = append(in, q[1:]), append(xs, vs[j])
				}
			}
			er := r.fields[k].r
			ks, ys := f.gather(er, in, xs)
			index, out = append(index, k), append(out, f.record(er, ks, ys))
		} else if len(p) == 1 {
			index, out = append(index, k), append(out, vs[i])
		}
	}
	return index, out
}

// record writes a struct from values for some of its fields.
func (f *fn) record(r *rep, index []int, vs []ex) ex {
	if r.k == kEmpty {
		for _, v := range vs {
			f.discard(v)
		}
		return atom("0", 0, r)
	}
	parts := make([]string, len(r.fields))
	sorted := sort.IntsAreSorted(index)
	for i, k := range index {
		if !sorted && worst(vs...) == 2 {
			vs[i] = f.spill(vs[i], "v")
		}
		parts[k] = vs[i].s
	}
	for i := range parts {
		if parts[i] == "" {
			parts[i] = f.c.zero(r.fields[i].r)
		}
	}
	return ex{s: f.c.typeName(r) + "(" + strings.Join(parts, ",") + ")", p: pAtom, st: worst(vs...), r: r}
}

// element is an item of a literal, which can leave out its own type.
func (f *fn) element(x ast.Expr, t types.Type) ex {
	if cl, ok := x.(*ast.CompositeLit); ok && cl.Type == nil {
		if p, ok := t.Underlying().(*types.Pointer); ok {
			return f.newComposite(cl, p.Elem())
		}
		return f.composite(cl, t)
	}
	return f.to(x, t)
}

func (f *fn) composite(e *ast.CompositeLit, t types.Type) ex {
	c := f.c
	r := c.rep(t)
	switch u := t.Underlying().(type) {
	case *types.Struct:
		index, vs := f.fieldValues(e, t)
		for i := range vs {
			vs[i] = f.snapshot(vs[i])
		}
		return f.record(r, index, vs)
	case *types.Slice, *types.Array:
		var et types.Type
		n := 0
		if a, ok := u.(*types.Array); ok {
			et = a.Elem()
			n = int(a.Len())
		} else {
			et = u.(*types.Slice).Elem()
		}
		er := c.elem(et)
		var at []int
		next := 0
		keyed := false
		for _, el := range e.Elts {
			if kv, ok := el.(*ast.KeyValueExpr); ok {
				k, _ := constant.Int64Val(constant.ToInt(f.q.Info.Types[kv.Key].Value))
				next = int(k)
				keyed = true
			}
			at = append(at, next)
			next++
			n = max(n, next)
		}
		val := func(i int) ast.Expr {
			if kv, ok := e.Elts[i].(*ast.KeyValueExpr); ok {
				return kv.Value
			}
			return e.Elts[i]
		}
		if r.k == kSlice && !keyed && len(e.Elts) <= 6 {
			var fs []func() ex
			for i := range e.Elts {
				fs = append(fs, func() ex { return f.element(val(i), et) })
			}
			return f.list(f.operands(fs...), er, e.Lbrace)
		}
		if r.k == kEmpty || er.size == 0 {
			for i := range e.Elts {
				f.discard(f.element(val(i), et))
			}
			if r.k == kSlice {
				return atom(fmt.Sprintf("Slice(1,%d,%d)", n, n), 0, r)
			}
			return atom("0", 0, r)
		}
		l := f.fresh("list")
		size := er.words(n)
		if size > 0 && r.k == kSlice && !er.holdsArray() && f.inFrame(e.Lbrace) {
			f.line("let %s=clear_frame(%s,%d)", l, f.spot(size), size)
		} else {
			f.line("let %s=alloc(%d)", l, max(1, size))
		}
		for i := range e.Elts {
			v := f.element(val(i), et)
			if !v.zero {
				f.put(er, plus(er.first(l), at[i]*er.size), v)
			}
		}
		if r.k == kSlice {
			return atom(fmt.Sprintf("Slice(%s,%d,%d)", er.first(l), n, n), 0, r)
		}
		x := atom(l, 0, r)
		x.fresh = true
		return x
	case *types.Map:
		m := f.newMap(u)
		if len(e.Elts) == 0 {
			return m
		}
		l := f.fresh("map")
		f.line("let %s=%s", l, m.s)
		set := c.mapSetter(c.rep(u.Key()), c.rep(u.Elem()))
		for _, el := range e.Elts {
			kv := el.(*ast.KeyValueExpr)
			v := f.operands(func() ex { return f.element(kv.Key, u.Key()) }, func() ex { return f.element(kv.Value, u.Elem()) })
			f.line("%s(%s,%s,%s)", set, l, v[0].s, v[1].s)
		}
		return atom(l, 0, repPtr)
	}
	return atom(f.trapValue(e, "literal of %s", t), 2, r)
}

// newComposite puts a literal straight into the heap.
func (f *fn) newComposite(e *ast.CompositeLit, t types.Type) ex {
	c := f.c
	r := c.rep(t)
	if _, ok := t.Underlying().(*types.Struct); !ok {
		v := f.composite(e, t)
		if r.k == kArray {
			return v
		}
		return ex{s: c.boxer(r) + "(" + v.s + ")", p: pAtom, st: 2, r: repPtr}
	}
	if r.k == kEmpty || len(e.Elts) == 0 {
		if r.k == kEmpty {
			f.composite(e, t)
		}
		return ex{s: fmt.Sprintf("alloc(%d)", max(1, r.size)), p: pAtom, st: 2, r: repPtr}
	}
	index, vs := f.fieldValues(e, t)
	return ex{s: f.maker(r, index) + "(" + joinEx(vs) + ")", p: pAtom, st: 2, r: repPtr}
}

func joinEx(vs []ex) string {
	var out []string
	for _, v := range vs {
		out = append(out, v.s)
	}
	return strings.Join(out, ",")
}

func (f *fn) maker(r *rep, index []int) string {
	c := f.c
	return c.helper(fmt.Sprintf("make:%s:%v", r.sfx, index), "new_"+r.name, func(name string) string {
		var ps, s strings.Builder
		for _, k := range index {
			fd := r.fields[k]
			ps.WriteString("," + fd.name + ":" + c.typeName(fd.r))
			if st := c.store(fd.r, plus("p_", fd.off), fd.name); st != "" {
				s.WriteString("  " + st + "\n")
			}
		}
		return fmt.Sprintf("fn %s(self:G%s)->usize = {\n  let p_=alloc(%d)\n%s  p_\n}", name, ps.String(), r.size, s.String())
	})
}
