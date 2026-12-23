package main

import (
	"go/ast"
	"go/token"
	"go/types"
	"reflect"
	"slices"
)

// Slop has no exceptions, and a panic normally stops the program. Some Go
// programs use one to leave a deep call instead, and catch it like this:
//
//	defer func() {
//		if _, ok := recover().(giveUp); ok { … }
//	}()
//
// A panic with a type that some recover asks for is thrown. Words 2 and 3 hold
// the value on its way up, and each call that can throw is followed by a test
// that runs the deferred functions and returns. Words 4 and 5 hold the value
// while deferred functions run, which is where recover takes it from. A recover
// that asks for an interface such as error doesn't count: too much would throw.
type throwing struct {
	caught []types.Type
	bodies map[ast.Node]*thrower // by *ast.FuncDecl, *ast.FuncLit or *ast.RangeStmt
	// What a call of a function value can reach, by type. A type that mentions
	// a type parameter goes by its number of parameters instead.
	values  map[string]bool
	open    map[int]bool
	loose   map[int]bool          // both kinds
	methods map[string][]*thrower // by name
	// Types that some struct embeds, so its methods can come from them, and the
	// names of the methods that it can get from an interface in the same way.
	embedded map[*types.TypeName]bool
	borrowed map[string]bool
	// Local variables that hold one function and are only ever called.
	helpers map[types.Object]*ast.FuncLit
	c       *ctx
}

type thrower struct {
	q      *pkg
	calls  []*ast.CallExpr
	loops  []*ast.RangeStmt // over functions
	throws bool
	stop   token.Pos          // from here on, a deferred function recovers what is thrown
	values []*types.Signature // the types it has where it's used as a value
	method *types.Func
}

func builtin(info *types.Info, e ast.Expr, name string) bool {
	id, ok := ast.Unparen(e).(*ast.Ident)
	if !ok {
		return false
	}
	b, ok := info.Uses[id].(*types.Builtin)
	return ok && b.Name() == name
}

func recovers(info *types.Info, e ast.Expr) bool {
	c, ok := ast.Unparen(e).(*ast.CallExpr)
	return ok && builtin(info, c.Fun, "recover")
}

// findThrowing works out which functions can throw, or returns nil when
// nothing in the program's own modules catches a type.
func findThrowing(c *ctx) *throwing {
	p := c.p
	t := &throwing{bodies: map[ast.Node]*thrower{}, values: map[string]bool{}, open: map[int]bool{}, loose: map[int]bool{}, methods: map[string][]*thrower{}, embedded: map[*types.TypeName]bool{}, borrowed: map[string]bool{}, helpers: map[types.Object]*ast.FuncLit{}, c: c}
	for _, q := range p.all {
		if !q.Module {
			continue
		}
		for _, f := range q.Files {
			held := map[types.Object]bool{}
			hold := func(to, from ast.Expr) {
				if id, ok := to.(*ast.Ident); ok && id.Name != "_" && recovers(q.Info, from) {
					held[q.Info.ObjectOf(id)] = true
				}
			}
			ask := func(x ast.Expr, list ...ast.Expr) {
				id, _ := ast.Unparen(x).(*ast.Ident)
				if !recovers(q.Info, x) && (id == nil || !held[q.Info.ObjectOf(id)]) {
					return
				}
				for _, e := range list {
					if to := q.Info.Types[e]; isTypeParam(to.Type) {
						t.caught = append(t.caught, p.typeArgs()...)
					} else if !to.IsNil() && !types.IsInterface(to.Type) {
						t.caught = append(t.caught, to.Type)
					}
				}
			}
			assign := func(s ast.Stmt) {
				if n, ok := s.(*ast.AssignStmt); ok && len(n.Lhs) == len(n.Rhs) {
					for i, x := range n.Rhs {
						hold(n.Lhs[i], x)
					}
				}
			}
			ast.Inspect(f, func(n ast.Node) bool {
				switch n := n.(type) {
				case *ast.AssignStmt:
					assign(n)
				case *ast.ValueSpec:
					for i, x := range n.Values {
						hold(n.Names[i], x)
					}
				case *ast.TypeAssertExpr:
					if n.Type != nil {
						ask(n.X, n.Type)
					}
				case *ast.TypeSwitchStmt:
					assign(n.Init)
					for _, cl := range n.Body.List {
						ask(switched(n), cl.(*ast.CaseClause).List...)
					}
				}
				return true
			})
		}
	}
	if len(t.caught) == 0 {
		return nil
	}
	used := map[types.Object][]*types.Signature{}
	named := map[string][]*thrower{} // all methods by name
	for _, q := range p.all {
		for _, f := range q.Files {
			ast.Inspect(f, func(n ast.Node) bool {
				if s, ok := n.(*ast.StructType); ok {
					t.embeds(q, s)
				}
				return true
			})
			for _, d := range f.Decls {
				if fd, ok := d.(*ast.FuncDecl); ok && fd.Body != nil {
					o, _ := q.Info.Defs[fd.Name].(*types.Func)
					if o == nil {
						continue
					}
					b := t.scan(q, fd, fd.Body, used)
					if fd.Recv != nil {
						b.method = o
						named[o.Name()] = append(named[o.Name()], b)
					}
				} else {
					t.scan(q, d, d, used)
				}
			}
		}
	}
	for o, as := range used {
		if f, ok := o.(*types.Func); ok {
			if b := t.bodies[p.decls[f]]; b != nil {
				b.values = append(b.values, as...)
			} else if r := f.Signature().Recv(); r != nil && types.IsInterface(r.Type()) {
				for _, b := range named[f.Name()] {
					b.values = append(b.values, as...)
				}
			}
		}
		delete(t.helpers, o)
	}
	for _, lit := range t.helpers {
		t.bodies[lit].values = nil
	}
	for again := true; again; {
		again = false
		for _, b := range t.bodies {
			if b.throws {
				continue
			}
			for _, c := range b.calls {
				b.throws = b.throws || (b.stop == 0 || c.Pos() < b.stop) && t.call(b.q, c)
			}
			for _, s := range b.loops {
				b.throws = b.throws || (b.stop == 0 || s.Pos() < b.stop) && t.loop(b.q, s)
			}
			if b.throws {
				again = true
				for _, sig := range b.values {
					n := sig.Params().Len()
					t.loose[n] = true
					if hasParam(sig) {
						t.open[n] = true
					} else {
						t.values[t.c.spell(sig, true)] = true
					}
				}
				if b.method != nil {
					t.methods[b.method.Name()] = append(t.methods[b.method.Name()], b)
				}
			}
		}
	}
	return t
}

func (t *throwing) scan(q *pkg, key, body ast.Node, used map[types.Object][]*types.Signature) *thrower {
	b := &thrower{q: q}
	t.bodies[key] = b
	if block, ok := body.(*ast.BlockStmt); ok {
		for _, s := range block.List {
			if d, ok := s.(*ast.DeferStmt); ok && b.stop == 0 && t.stopper(q, d.Call) {
				b.stop = d.End()
			}
		}
	}
	called, whole, started := map[*ast.Ident]bool{}, map[*ast.Ident]ast.Expr{}, map[*ast.CallExpr]bool{}
	var visit func(ast.Node) bool
	visit = func(n ast.Node) bool {
		switch n := n.(type) {
		case *ast.FuncLit:
			t.scan(q, n, n.Body, used).values = []*types.Signature{q.Info.TypeOf(n).(*types.Signature)}
			return false
		case *ast.SelectorExpr:
			whole[n.Sel] = n
		case *ast.GoStmt:
			started[n.Call] = true // Its panic doesn't come back here.
		case *ast.RangeStmt:
			over := signature(q.Info.TypeOf(n.X))
			if over == nil {
				return true
			}
			// The function that the loop goes over calls the body.
			for _, e := range []ast.Expr{n.Key, n.Value, n.X} {
				if e != nil {
					ast.Inspect(e, visit)
				}
			}
			in := t.scan(q, n, n.Body, used)
			in.values = []*types.Signature{signature(over.Params().At(0).Type())}
			in.stop = 0 // Its deferred calls run at the end of the function.
			b.loops = append(b.loops, n)
			return false
		case *ast.CallExpr:
			if !started[n] {
				b.calls = append(b.calls, n)
			}
			switch f := ast.Unparen(n.Fun).(type) {
			case *ast.Ident:
				called[f] = true
			case *ast.SelectorExpr:
				called[f.Sel] = true
			case *ast.IndexExpr:
				if id, ok := f.X.(*ast.Ident); ok {
					called[id] = true
				} else if s, ok := f.X.(*ast.SelectorExpr); ok {
					called[s.Sel] = true
				}
			}
		case *ast.AssignStmt:
			for i, l := range n.Lhs {
				id, ok := l.(*ast.Ident)
				if !ok {
					continue
				}
				if o := q.Info.Uses[id]; o != nil {
					used[o] = nil
				} else if len(n.Rhs) == len(n.Lhs) {
					if lit, ok := ast.Unparen(n.Rhs[i]).(*ast.FuncLit); ok {
						t.helpers[q.Info.Defs[id]] = lit
					}
				}
			}
		case *ast.Ident:
			if called[n] {
				break
			}
			switch o := q.Info.Uses[n].(type) {
			case *types.Func:
				as := q.Info.TypeOf(n)
				if e := whole[n]; e != nil {
					as = q.Info.TypeOf(e) // A method expression also takes the receiver.
				}
				if in, ok := q.Info.Instances[n]; ok {
					as = in.Type
				}
				if sig, ok := as.(*types.Signature); ok {
					used[o.Origin()] = append(used[o.Origin()], sig)
				}
			case *types.Var:
				used[o] = nil
			}
		}
		return true
	}
	ast.Inspect(body, visit)
	return b
}

// embeds notes where a struct can get its methods from.
func (t *throwing) embeds(q *pkg, s *ast.StructType) {
	for _, fd := range s.Fields.List {
		if fd.Names != nil {
			continue
		}
		to := q.Info.TypeOf(fd.Type)
		if it, ok := to.Underlying().(*types.Interface); ok {
			for m := range it.Methods() {
				t.borrowed[m.Name()] = true
			}
		} else if n := recvNamed(to); n != nil {
			t.embedded[n.Obj()] = true
		}
	}
}

// typeArgs lists the types that generic code in the program's own modules gets.
// It doesn't matter for which parameter, because generic code can pass them on.
func (p *program) typeArgs() (out []types.Type) {
	for _, q := range p.all {
		if !q.Module {
			continue
		}
		for _, in := range q.Info.Instances {
			for a := range in.TypeArgs.Types() {
				if !types.IsInterface(a) {
					out = append(out, a)
				}
			}
		}
	}
	return out
}

// signature gives the function behind a type or a type parameter, if any.
func signature(t types.Type) *types.Signature {
	if t == nil {
		return nil // The library can use something that the overlay lacks.
	}
	if p, ok := types.Unalias(t).(*types.TypeParam); ok {
		return behind(p.Constraint())
	}
	sig, _ := t.Underlying().(*types.Signature)
	return sig
}

// behind does the same for a constraint.
func behind(t types.Type) *types.Signature {
	switch u := t.Underlying().(type) {
	case *types.Signature:
		return u
	case *types.Interface:
		for e := range u.EmbeddedTypes() {
			if list, ok := e.(*types.Union); ok {
				e = list.Term(0).Type()
			}
			if sig := behind(e); sig != nil {
				return sig
			}
		}
	}
	return nil
}

// stopper says whether a deferred call always reaches a recover of its own. It
// looks no further than the first place where the code can branch.
func (t *throwing) stopper(q *pkg, c *ast.CallExpr) bool {
	var body *ast.BlockStmt
	if lit, ok := ast.Unparen(c.Fun).(*ast.FuncLit); ok {
		body = lit.Body
	} else if o := called(q.Info, c); o != nil && t.c.p.decls[o.Origin()] != nil {
		body, q = t.c.p.decls[o.Origin()].Body, t.c.p.home[o.Origin()]
	}
	found, branched := false, false
	if body != nil {
		ast.Inspect(body, func(n ast.Node) bool {
			switch n := n.(type) {
			case *ast.FuncLit:
				return false
			case *ast.BlockStmt:
				branched = branched || n != body
			case *ast.CaseClause, *ast.ReturnStmt, *ast.BranchStmt:
				branched = true
			case *ast.BinaryExpr:
				branched = branched || n.Op == token.LAND || n.Op == token.LOR
			case ast.Expr:
				found = found || !branched && recovers(q.Info, n)
			}
			return !branched && !found
		})
	}
	return found
}

// called gives the function or method that a call names, if any.
func called(info *types.Info, c *ast.CallExpr) *types.Func {
	f := ast.Unparen(c.Fun)
	switch x := f.(type) {
	case *ast.IndexExpr:
		f = x.X
	case *ast.IndexListExpr:
		f = x.X
	}
	switch x := f.(type) {
	case *ast.Ident:
		o, _ := info.Uses[x].(*types.Func)
		return o
	case *ast.SelectorExpr:
		o, _ := info.Uses[x.Sel].(*types.Func)
		return o
	}
	return nil
}

// hasParam says whether a type mentions a type parameter.
func hasParam(t types.Type) bool {
	switch t := types.Unalias(t).(type) {
	case *types.TypeParam:
		return true
	case *types.Named:
		for a := range t.TypeArgs().Types() {
			if hasParam(a) {
				return true
			}
		}
	case *types.Tuple:
		for v := range t.Variables() {
			if hasParam(v.Type()) {
				return true
			}
		}
	case *types.Signature:
		return hasParam(t.Params()) || hasParam(t.Results())
	case *types.Struct:
		for v := range t.Fields() {
			if hasParam(v.Type()) {
				return true
			}
		}
	case *types.Interface:
		for m := range t.Methods() {
			if hasParam(m.Type()) {
				return true
			}
		}
	case *types.Map:
		return hasParam(t.Key()) || hasParam(t.Elem())
	case interface{ Elem() types.Type }:
		return hasParam(t.Elem())
	}
	return false
}

// call says whether a call can throw.
func (t *throwing) call(q *pkg, c *ast.CallExpr) bool {
	fun := ast.Unparen(c.Fun)
	if tv := q.Info.Types[fun]; tv.IsType() {
		return false
	}
	if id, ok := fun.(*ast.Ident); ok {
		if b, ok := q.Info.Uses[id].(*types.Builtin); ok {
			return b.Name() == "panic" && (t.catches(q.Info.TypeOf(c.Args[0])) || isTypeParam(q.Info.TypeOf(c.Args[0])))
		}
	}
	if lit, ok := fun.(*ast.FuncLit); ok {
		return t.bodies[lit].throws
	}
	if id, ok := fun.(*ast.Ident); ok {
		if lit := t.helpers[q.Info.Uses[id]]; lit != nil {
			return t.bodies[lit].throws
		}
	}
	tt := q.Info.TypeOf(fun)
	if tt == nil {
		return false
	}
	if o := called(q.Info, c); o != nil {
		if r := o.Signature().Recv(); r != nil && (types.IsInterface(r.Type()) || isTypeParam(r.Type())) {
			return slices.ContainsFunc(t.methods[o.Name()], func(b *thrower) bool { return t.reaches(o, b.method) })
		}
		b := t.bodies[t.c.p.decls[o.Origin()]]
		return b != nil && b.throws
	}
	sig := signature(tt)
	return sig != nil && t.value(sig)
}

// value says whether a call of a function value can throw.
func (t *throwing) value(sig *types.Signature) bool {
	n := sig.Params().Len()
	return t.open[n] || t.values[t.c.spell(sig, true)] || hasParam(sig) && t.loose[n]
}

// reaches says whether a call of an interface's method can end up in m.
func (t *throwing) reaches(o, m *types.Func) bool {
	want, sig := o.Signature(), m.Signature()
	if want.Params().Len() != sig.Params().Len() {
		return false
	}
	to := recvNamed(sig.Recv().Type())
	if hasParam(want) || hasParam(sig) || hasParam(want.Recv().Type()) || to.TypeArgs().Len() > 0 {
		return true
	}
	if t.c.spell(want, true) != t.c.spell(sig, true) {
		return false
	}
	it, ok := want.Recv().Type().Underlying().(*types.Interface)
	if !ok || t.embedded[to.Obj()] || t.borrowed[o.Name()] {
		return true
	}
	missing, _ := types.MissingMethod(types.NewPointer(to), it, true)
	return missing == nil
}

// starts says whether setting a package variable can throw.
func (t *throwing) starts(q *pkg, e ast.Expr) bool {
	found := false
	ast.Inspect(e, func(n ast.Node) bool {
		c, ok := n.(*ast.CallExpr)
		found = found || ok && t.call(q, c)
		_, lit := n.(*ast.FuncLit)
		return !found && !lit
	})
	return found
}

// loop says whether a loop over a function can throw.
func (t *throwing) loop(q *pkg, s *ast.RangeStmt) bool {
	sig := signature(q.Info.TypeOf(s.X))
	return sig != nil && (t.bodies[s] != nil && t.bodies[s].throws || t.value(sig))
}

// catches says whether a recover may ask for a type.
func (t *throwing) catches(x types.Type) bool {
	return slices.ContainsFunc(t.caught, func(c types.Type) bool { return fits(c, x) })
}

// fits says whether two types can be the same once generic code has its types.
// All instances of a generic type count as one, and so do those of a type
// inside a generic function. A panic that nothing recovers still stops the
// program, so a wrong yes only costs time.
func fits(a, b types.Type) bool {
	a, b = types.Unalias(a), types.Unalias(b)
	if isTypeParam(a) || isTypeParam(b) || types.Identical(a, b) {
		return true
	}
	if x, ok := a.(*types.Named); ok {
		y, ok := b.(*types.Named)
		return ok && x.Obj().Pkg() == y.Obj().Pkg() && x.Obj().Pos() == y.Obj().Pos()
	}
	x, y := parts(a), parts(b)
	return len(x) > 0 && reflect.TypeOf(a) == reflect.TypeOf(b) && slices.EqualFunc(x, y, fits)
}

// parts lists the types that a type is made of.
func parts(t types.Type) (out []types.Type) {
	switch t := t.(type) {
	case *types.Map:
		return []types.Type{t.Key(), t.Elem()}
	case *types.Struct:
		for v := range t.Fields() {
			out = append(out, v.Type())
		}
	case *types.Signature:
		for v := range t.Params().Variables() {
			out = append(out, v.Type())
		}
		for v := range t.Results().Variables() {
			out = append(out, v.Type())
		}
	case *types.Interface:
		for m := range t.Methods() {
			out = append(out, m.Type())
		}
	case interface{ Elem() types.Type }:
		return []types.Type{t.Elem()}
	}
	return
}

// checked follows a call that can throw with the way out. A panic in a go
// statement ends the program, because nothing can catch it.
func (f *fn) checked(e *ast.CallExpr, v ex) ex {
	t := f.c.throwing
	if t == nil || !t.call(f.q, e) {
		return v
	}
	if v.r == nil || v.r.k == kUnit {
		f.stmtLine(v.s)
		v = ex{s: "()", p: pAtom, r: repUnit}
	} else {
		v = f.spill(v, "v")
	}
	if e == f.going {
		f.line("%s", uncaught)
	} else {
		f.unwindIfThrown()
	}
	return v
}

// uncaught stops the program if a thrown value has nowhere left to go.
const uncaught = "uncaught()"

func (f *fn) unwindIfThrown() {
	f.line("if heap_get(self.h,2)!=0 {")
	f.ind++
	f.unwind()
	f.ind--
	f.line("}")
}

// unwind leaves a function while a value is on its way up.
func (f *fn) unwind() {
	if f.yield != nil {
		f.line("return false") // The function that the loop goes over sees it next.
		return
	}
	f.runDefers()
	if f.res == nil || f.res.k == kUnit {
		f.line("return ()")
	} else if f.defers != "" && f.named != nil {
		f.line("return %s", f.namedResult().s)
	} else {
		f.line("return %s", f.c.zero(f.res))
	}
}

// throw reports whether a panic is one that something catches.
func (f *fn) throw(e *ast.CallExpr) bool {
	t := f.c.throwing
	if t == nil || !t.catches(f.typeOf(e.Args[0])) {
		return false
	}
	v := f.spill(f.to(e.Args[0], types.NewInterfaceType(nil, nil)), "thrown")
	f.line("heap_set(self.h,2,%s.t)", v.s)
	f.line("heap_set(self.h,3,%s.v)", v.s)
	f.unwind()
	return true
}
