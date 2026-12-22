package main

import (
	"fmt"
	"go/ast"
	"go/constant"
	"go/token"
	"go/types"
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
		return atom(f.trapValue(e, "call of %s", f.typeOf(e.Fun)), 2, repPtr)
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
	fs = append(fs, f.arguments(e, sig)...)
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

func (f *fn) arguments(e *ast.CallExpr, sig *types.Signature) []func() ex {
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
					return f.list(vs, f.c.elem(et), e.Lparen)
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
				return f.list(f.operands(gs...), f.c.elem(et), e.Lparen)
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
			return ex{s: fmt.Sprint(u.Len()), p: pAtom, r: intR, lit: true}
		case *types.Pointer:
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
			text := false
			if b, ok := f.typeOf(e.Args[1]).Underlying().(*types.Basic); ok && b.Info()&types.IsString != 0 {
				text = true
			}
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
		for _, a := range e.Args[1:] {
			fs = append(fs, func() ex { return f.to(a, st.Elem()) })
		}
		v := f.operands(fs...)
		n := c.helper("append:"+r.sfx, "append_"+r.sfx, func(name string) string {
			s := c.store(r, fmt.Sprintf("d.at+usize(s.len)*%d", r.size), "x")
			if s != "" {
				s = "  " + s + "\n"
			}
			if r == repByte {
				return "fn " + name + "(self:G,s:Slice,x:u8)->Slice = {\n  let d=grown_bytes(s,1)\n  put_byte(d.at+usize(s.len),x)\n  d\n}"
			}
			return fmt.Sprintf("fn %s(self:G,s:Slice,x:%s)->Slice = {\n  let d=grown(s,1,%d)\n%s  d\n}", name, c.typeName(r), r.size, s)
		})
		// append(list[:i], x, list[i]) reads the last value before it writes x.
		if len(v) > 2 && worst(v[2:]...) > 0 {
			for i := range v {
				v[i] = f.spill(v[i], "v")
			}
		}
		s := v[0].s
		for _, x := range v[1:] {
			s = n + "(" + s + "," + x.s + ")"
		}
		return ex{s: s, p: pAtom, st: 2, r: repSlice}
	case "copy":
		if b, ok := f.typeOf(e.Args[1]).Underlying().(*types.Basic); ok && b.Info()&types.IsString != 0 {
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
	case "delete":
		m := f.typeOf(e.Args[0]).Underlying().(*types.Map)
		v := f.operands(arg(0), func() ex { return f.to(e.Args[1], m.Key()) })
		kr := c.rep(m.Key())
		return ex{s: "map_drop(" + v[0].s + "," + c.find(kr, v[0].s, v[1].s) + ")", p: pAtom, st: 2, r: repUnit}
	case "clear":
		v := f.expr(e.Args[0])
		switch u := f.typeOf(e.Args[0]).Underlying().(type) {
		case *types.Map:
			return ex{s: "map_empty(" + v.s + ")", p: pAtom, st: 2, r: repUnit}
		case *types.Slice:
			if isByte(u.Elem()) {
				return ex{s: "clear_bytes(" + v.s + ")", p: pAtom, st: 2, r: repUnit}
			}
			return ex{s: fmt.Sprintf("clear_slice(%s,%d)", v.s, c.rep(u.Elem()).size), p: pAtom, st: 2, r: repUnit}
		}
	case "panic":
		v := f.expr(e.Args[0])
		if v.r != nil && v.r.k == kText {
			return ex{s: "trap(" + v.s + ")", p: pAtom, st: 2, r: repUnit}
		}
		v = f.to(e.Args[0], types.NewInterfaceType(nil, nil))
		f.discard(v)
		return ex{s: "trap(\"panic\")", p: pAtom, st: 2, r: repUnit}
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
			return "fn " + n + "(a b:" + r.name + ")->" + r.name + " !{} = if " + test + " then a else b"
		})
		s := v[0].s
		for _, x := range v[1:] {
			s = n + "(" + s + "," + x.s + ")"
		}
		return ex{s: s, p: pAtom, st: worst(v...), r: r}
	case "print", "println":
		for i := range e.Args {
			f.discard(arg(i)())
		}
		return ex{s: "()", p: pAtom, st: 0, r: repUnit}
	case "String": // unsafe.String(&b[0],n)
		v := f.operands(arg(0), arg(1))
		return ex{s: "text_from_bytes(Slice(" + v[0].s + "," + v[1].s + "," + v[1].s + "))", p: pAtom, st: 2, r: c.rep(types.Typ[types.String])}
	case "Sizeof":
		return ex{s: fmt.Sprint(types.SizesFor("gc", "amd64").Sizeof(f.typeOf(e.Args[0]))), p: pAtom, r: c.rep(types.Typ[types.Uintptr]), lit: true}
	}
	return atom(f.trapValue(e, "builtin %s", name), 2, c.rep(f.typeOf(e)))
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

func (f *fn) conversion(e ast.Expr, to types.Type) ex {
	c := f.c
	if f.isNil(e) {
		return f.zeroEx(to)
	}
	from := f.typeOf(e)
	if in, ok := ast.Unparen(e).(*ast.CallExpr); ok && isUnsafe(from) && pointsToWords(to) && f.q.Info.Types[in.Fun].IsType() && pointsToWords(f.typeOf(in.Args[0])) {
		// (*T)(unsafe.Pointer(p)) only changes the type.
		v := f.expr(in.Args[0])
		v.r = c.rep(to)
		return v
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
				if isByte(a.Elem()) {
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
			return ex{s: "rune_text(" + f.toInt(v, c.rep(types.Typ[types.Int32])).s + ")", p: pAtom, st: v.st, r: tr}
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
		r := f.toInt(ex{s: "real_int(" + v.s + ")", p: pAtom, st: v.st, r: c.rep(types.Typ[types.Int])}, tr)
		if tr.name == "usize" || tr.name == "u64" {
			return ex{s: tr.name + "(real_uint(" + v.s + "))", p: pAtom, st: v.st, r: tr}
		}
		return r
	case tr.k == kReal && fr.k == kInt:
		v = f.typed(v)
		if fr.signed {
			return ex{s: "int_real(" + f.toInt(v, c.rep(types.Typ[types.Int])).s + ")", p: pAtom, st: v.st, r: tr}
		}
		return ex{s: "real(" + f.toInt(v, c.rep(types.Typ[types.Uint])).s + ")", p: pAtom, st: v.st, r: tr}
	case tr.k == kStruct && fr != tr:
		// Two struct types with the same fields.
		t := f.spill(v, "v")
		var parts []string
		for _, fd := range fr.fields {
			parts = append(parts, t.s+"."+fd.name)
		}
		return ex{s: c.typeName(tr) + "(" + strings.Join(parts, ",") + ")", p: pAtom, st: t.st, r: tr}
	}
	v.r = tr
	return v
}

// fieldValues evaluates a struct literal's values in the order written.
// nest moves keys that name a field of an embedded struct into a literal for
// that struct.
func (f *fn) nest(e *ast.CompositeLit, t types.Type) *ast.CompositeLit {
	st := t.Underlying().(*types.Struct)
	var out []ast.Expr
	inner := map[int]*ast.CompositeLit{}
	for _, el := range e.Elts {
		kv, ok := el.(*ast.KeyValueExpr)
		if !ok {
			return e
		}
		_, index, _ := types.LookupFieldOrMethod(t, true, f.q.Types, kv.Key.(*ast.Ident).Name)
		if len(index) < 2 {
			out = append(out, el)
			continue
		}
		in := inner[index[0]]
		if in == nil {
			in = &ast.CompositeLit{}
			inner[index[0]] = in
			out = append(out, &ast.KeyValueExpr{Key: ast.NewIdent(st.Field(index[0]).Name()), Value: in})
		}
		in.Elts = append(in.Elts, el)
	}
	if len(inner) == 0 {
		return e
	}
	return &ast.CompositeLit{Type: e.Type, Elts: out}
}

func (f *fn) fieldValues(e *ast.CompositeLit, st *types.Struct) (index []int, vs []ex) {
	var fs []func() ex
	for i, el := range e.Elts {
		k := i
		x := el
		if kv, ok := el.(*ast.KeyValueExpr); ok {
			x = kv.Value
			name := kv.Key.(*ast.Ident).Name
			for j := 0; j < st.NumFields(); j++ {
				if st.Field(j).Name() == name {
					k = j
				}
			}
		}
		index = append(index, k)
		fs = append(fs, func() ex { return f.element(x, st.Field(k).Type()) })
	}
	return index, f.operands(fs...)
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
		if r.k == kEmpty {
			return atom("0", 0, r)
		}
		index, vs := f.fieldValues(f.nest(e, t), u)
		parts := make([]string, len(r.fields))
		sorted := true
		for i, k := range index {
			if i > 0 && index[i-1] > k {
				sorted = false
			}
		}
		for i, k := range index {
			if !sorted && worst(vs...) == 2 {
				vs[i] = f.spill(vs[i], "v")
			}
			parts[k] = vs[i].s
		}
		for i := range parts {
			if parts[i] == "" {
				parts[i] = c.zero(r.fields[i].r)
			}
		}
		return ex{s: c.typeName(r) + "(" + strings.Join(parts, ",") + ")", p: pAtom, st: worst(vs...), r: r}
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
				f.stmtLine(c.store(er, plus(er.first(l), at[i]*er.size), v.s))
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
	st, ok := t.Underlying().(*types.Struct)
	if !ok {
		v := f.composite(e, t)
		if r.k == kArray {
			return v
		}
		return ex{s: c.boxer(r) + "(" + v.s + ")", p: pAtom, st: 2, r: repPtr}
	}
	if r.k == kEmpty || len(e.Elts) == 0 {
		return ex{s: fmt.Sprintf("alloc(%d)", max(1, r.size)), p: pAtom, st: 2, r: repPtr}
	}
	index, vs := f.fieldValues(f.nest(e, t), st)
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
