package main

import (
	"go/ast"
	"go/types"
	"strings"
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
	bodies map[ast.Node]*thrower // by *ast.FuncDecl or *ast.FuncLit
	// The functions that a call through a value or an interface can reach.
	values  map[string]bool
	methods map[string][]types.Type // receivers by name and shape
	loose   map[int]bool            // values by number of parameters
	// Local variables that hold one function and are only ever called.
	helpers map[types.Object]*ast.FuncLit
	p       *program
}

type thrower struct {
	q      *pkg
	calls  []*ast.CallExpr
	throws bool
	stops  bool // a deferred function calls recover
	sig    string
	count  int
	value  bool // used as a value
	method string
	recv   types.Type
}

func shape(sig *types.Signature) string {
	var b strings.Builder
	for i := 0; i < sig.Params().Len(); i++ {
		b.WriteString(types.TypeString(sig.Params().At(i).Type(), nil) + ",")
	}
	b.WriteString(")")
	for i := 0; i < sig.Results().Len(); i++ {
		b.WriteString(types.TypeString(sig.Results().At(i).Type(), nil) + ",")
	}
	return b.String()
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
func findThrowing(p *program) *throwing {
	t := &throwing{bodies: map[ast.Node]*thrower{}, values: map[string]bool{}, methods: map[string][]types.Type{}, loose: map[int]bool{}, helpers: map[types.Object]*ast.FuncLit{}, p: p}
	for _, q := range p.all {
		if !q.Module {
			continue
		}
		for _, f := range q.Files {
			held := map[types.Object]bool{}
			ast.Inspect(f, func(n ast.Node) bool {
				switch n := n.(type) {
				case *ast.AssignStmt:
					if len(n.Lhs) == 1 && len(n.Rhs) == 1 && recovers(q.Info, n.Rhs[0]) {
						if id, ok := n.Lhs[0].(*ast.Ident); ok {
							held[q.Info.Defs[id]] = true
						}
					}
				case *ast.TypeAssertExpr:
					id, _ := ast.Unparen(n.X).(*ast.Ident)
					if n.Type != nil && (recovers(q.Info, n.X) || id != nil && q.Info.Uses[id] != nil && held[q.Info.Uses[id]]) {
						if to := q.Info.Types[n.Type].Type; !types.IsInterface(to) {
							t.caught = append(t.caught, to)
						}
					}
				}
				return true
			})
		}
	}
	if len(t.caught) == 0 {
		return nil
	}
	used := map[types.Object]bool{}
	for _, q := range p.all {
		for _, f := range q.Files {
			for _, d := range f.Decls {
				if fd, ok := d.(*ast.FuncDecl); ok && fd.Body != nil {
					o, _ := q.Info.Defs[fd.Name].(*types.Func)
					if o == nil {
						continue
					}
					sig := o.Type().(*types.Signature)
					b := t.scan(q, fd, fd.Body, used)
					b.sig, b.count = shape(sig), sig.Params().Len()
					if sig.Recv() != nil {
						b.method, b.recv = o.Name()+"("+b.sig, sig.Recv().Type()
					}
				} else {
					t.scan(q, d, d, used)
				}
			}
		}
	}
	for o := range used {
		if f, ok := o.(*types.Func); ok {
			if b := t.bodies[p.decls[f]]; b != nil {
				b.value = true
			}
		}
		delete(t.helpers, o)
	}
	for _, lit := range t.helpers {
		t.bodies[lit].value = false
	}
	for again := true; again; {
		again = false
		for _, b := range t.bodies {
			if b.throws || b.stops {
				continue
			}
			for _, c := range b.calls {
				if t.call(b.q, c) {
					b.throws, again = true, true
					if b.value {
						t.values[b.sig], t.loose[b.count] = true, true
					}
					if b.method != "" {
						t.methods[b.method] = append(t.methods[b.method], b.recv)
					}
					break
				}
			}
		}
	}
	return t
}

func (t *throwing) scan(q *pkg, key, body ast.Node, used map[types.Object]bool) *thrower {
	b := &thrower{q: q}
	t.bodies[key] = b
	called := map[*ast.Ident]bool{}
	ast.Inspect(body, func(n ast.Node) bool {
		switch n := n.(type) {
		case *ast.FuncLit:
			in := t.scan(q, n, n.Body, used)
			sig := q.Info.TypeOf(n).(*types.Signature)
			in.sig, in.count, in.value = shape(sig), sig.Params().Len(), true
			return false
		case *ast.CallExpr:
			b.calls = append(b.calls, n)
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
					used[o] = true
				} else if len(n.Rhs) == len(n.Lhs) {
					if lit, ok := ast.Unparen(n.Rhs[i]).(*ast.FuncLit); ok {
						t.helpers[q.Info.Defs[id]] = lit
					}
				}
			}
		case *ast.DeferStmt:
			b.stops = b.stops || t.stopper(q, n.Call)
		case *ast.Ident:
			if o, ok := q.Info.Uses[n].(*types.Func); ok && !called[n] {
				used[o.Origin()] = true
			} else if v, ok := q.Info.Uses[n].(*types.Var); ok && !called[n] {
				used[v] = true
			}
		}
		return true
	})
	return b
}

// stopper says whether a deferred call has a recover of its own.
func (t *throwing) stopper(q *pkg, c *ast.CallExpr) bool {
	var body *ast.BlockStmt
	if lit, ok := ast.Unparen(c.Fun).(*ast.FuncLit); ok {
		body = lit.Body
	} else if o := called(q.Info, c); o != nil && t.p.decls[o.Origin()] != nil {
		body, q = t.p.decls[o.Origin()].Body, t.p.home[o.Origin()]
	}
	found := false
	if body != nil {
		ast.Inspect(body, func(n ast.Node) bool {
			if _, ok := n.(*ast.FuncLit); ok {
				return false
			}
			if e, ok := n.(ast.Expr); ok && recovers(q.Info, e) {
				found = true
			}
			return true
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

func hasParam(sig *types.Signature) bool {
	found := false
	var walk func(t types.Type, depth int)
	walk = func(t types.Type, depth int) {
		switch t := types.Unalias(t).(type) {
		case *types.TypeParam:
			found = true
		case *types.Named:
			for i := 0; i < t.TypeArgs().Len(); i++ {
				walk(t.TypeArgs().At(i), depth+1)
			}
		case *types.Signature:
			for i := 0; i < t.Params().Len(); i++ {
				walk(t.Params().At(i).Type(), depth+1)
			}
			for i := 0; i < t.Results().Len(); i++ {
				walk(t.Results().At(i).Type(), depth+1)
			}
		case *types.Map:
			walk(t.Key(), depth+1)
			walk(t.Elem(), depth+1)
		case interface{ Elem() types.Type }:
			walk(t.Elem(), depth+1)
		}
	}
	walk(sig, 0)
	return found
}

// call says whether a call can throw.
func (t *throwing) call(q *pkg, c *ast.CallExpr) bool {
	fun := ast.Unparen(c.Fun)
	if tv := q.Info.Types[fun]; tv.IsType() {
		return false
	}
	if id, ok := fun.(*ast.Ident); ok {
		if b, ok := q.Info.Uses[id].(*types.Builtin); ok {
			return b.Name() == "panic" && t.catches(q.Info.TypeOf(c.Args[0]))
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
		sig := o.Type().(*types.Signature)
		if r := sig.Recv(); r != nil && (types.IsInterface(r.Type()) || isTypeParam(r.Type())) {
			// A type parameter could stand for any of them.
			it, sure := r.Type().Underlying().(*types.Interface)
			for _, m := range t.methods[o.Name()+"("+shape(sig)] {
				if _, ok := types.Unalias(m).(*types.Pointer); !ok {
					m = types.NewPointer(m)
				}
				if !sure || isTypeParam(r.Type()) || types.Implements(m, it) {
					return true
				}
			}
			return false
		}
		b := t.bodies[t.p.decls[o.Origin()]]
		return b != nil && b.throws
	}
	sig, ok := tt.Underlying().(*types.Signature)
	if !ok {
		return false
	}
	return t.values[shape(sig)] || hasParam(sig) && t.loose[sig.Params().Len()]
}

func (t *throwing) catches(x types.Type) bool {
	for _, c := range t.caught {
		if types.Identical(c, x) {
			return true
		}
	}
	return false
}

// checked follows a call that can throw with the way out.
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
	f.line("if word_get(self.h,2)!=0 {")
	f.ind++
	f.unwind(e)
	f.ind--
	f.line("}")
	return v
}

// unwind leaves a function while a value is on its way up.
func (f *fn) unwind(at ast.Node) {
	if f.yield != nil {
		f.line("trap(%s)", quote(f.bad(at, "panic in a loop over a function")))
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
	if t == nil || !t.call(f.q, e) {
		return false
	}
	v := f.spill(f.to(e.Args[0], types.NewInterfaceType(nil, nil)), "thrown")
	f.line("word_set(self.h,2,%s.t)", v.s)
	f.line("word_set(self.h,3,%s.v)", v.s)
	f.unwind(e)
	return true
}
