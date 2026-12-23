package main

import (
	"go/ast"
	"go/token"
	"go/types"
)

// In Go, a method that reads through a nil pointer panics, and fmt prints <nil>
// for that. Here such a read gives an arbitrary value, so fmt has to know before
// the call. The code in this file finds out what a method is sure to do first
// with its receiver.

const (
	nothing = iota // nothing that matters here
	reads          // It reads through the pointer, so Go panics.
	goesOn         // It can return, change the pointer or do something that shows.
)

// needsValue says whether a method of a pointer always reads through it.
func (c *ctx) needsValue(method *types.Selection, known map[types.Object]bool) bool {
	m := method.Obj().(*types.Func).Origin()
	return copies(method) || c.readsFirst(m, m.Signature().Recv(), known)
}

// copies says whether Go reads through a pointer to get at one of its methods,
// even if nothing calls it. An interface has no such methods.
func copies(method *types.Selection) bool {
	self := method.Obj().(*types.Func).Signature().Recv().Type()
	_, pointer := types.Unalias(self).(*types.Pointer)
	return len(method.Index()) > 1 || !pointer && !types.IsInterface(self)
}

// readsFirst is the same for any function and one of its pointers.
func (c *ctx) readsFirst(m *types.Func, v *types.Var, known map[types.Object]bool) bool {
	d := c.p.decls[m]
	if answer, ok := known[v]; ok || d == nil || d.Body == nil {
		return answer
	}
	known[v] = false // until it's known, for a function that calls itself
	w := nilWalk{c, c.p.home[m], map[types.Object]bool{v: true}, known}
	known[v] = w.first(d.Body) == reads
	return known[v]
}

// nilWalk follows one pointer and its copies through a function.
type nilWalk struct {
	c     *ctx
	q     *pkg
	same  map[types.Object]bool
	known map[types.Object]bool
}

func (w nilWalk) is(e ast.Expr) bool {
	switch e := ast.Unparen(e).(type) {
	case *ast.Ident:
		return w.same[w.q.Info.ObjectOf(e)]
	case *ast.CallExpr: // (*other)(p) is the same pointer.
		_, ok := w.q.Info.TypeOf(e).Underlying().(*types.Pointer)
		return ok && w.q.Info.Types[e.Fun].IsType() && w.is(e.Args[0])
	}
	return false
}

// changes says whether a function inside this one can change the pointer.
func (w nilWalk) changes(body ast.Node) (yes bool) {
	ast.Inspect(body, func(n ast.Node) bool {
		switch n := n.(type) {
		case *ast.AssignStmt:
			for _, e := range n.Lhs {
				yes = yes || w.is(e)
			}
		case *ast.RangeStmt:
			yes = yes || w.is(n.Key) || w.is(n.Value)
		case *ast.UnaryExpr:
			yes = yes || n.Op == token.AND && w.is(n.X)
		}
		return !yes
	})
	return
}

// global says whether others can see a change of this variable or of what's
// inside it.
func (w nilWalk) global(e ast.Expr) bool {
	for {
		switch x := ast.Unparen(e).(type) {
		case *ast.SelectorExpr:
			if w.q.Info.Selections[x] == nil {
				return true // It belongs to another package.
			}
			e = x.X
		case *ast.IndexExpr:
			e = x.X
		case *ast.StarExpr:
			e = x.X
		case *ast.Ident:
			o := w.q.Info.ObjectOf(x)
			return o != nil && o.Pkg() != nil && o.Parent() == o.Pkg().Scope()
		default:
			return false
		}
	}
}

// first goes through code in the order in which it runs and stops at the first
// thing that matters.
func (w nilWalk) first(root ast.Node) (what int) {
	then := func(parts ...ast.Node) bool {
		for _, n := range parts {
			if n != nil && what == nothing {
				what = w.first(n)
			}
		}
		return false
	}
	// This is for code that may not run. If it reads before it returns, Go panics
	// there too, so that doesn't change the answer.
	maybe := func(parts ...ast.Node) bool {
		for _, n := range parts {
			if n != nil && what == nothing && w.first(n) == goesOn {
				what = goesOn
			}
		}
		return false
	}
	end := func(is bool, how int) {
		if is && what == nothing {
			what = how
		}
	}
	ast.Inspect(root, func(n ast.Node) bool {
		if n == nil || what != nothing {
			return false
		} else if e, ok := n.(ast.Expr); ok && w.q.Info.Types[e].Value != nil {
			return false // Go works out the length of an array without reading it.
		}
		switch n := n.(type) {
		case *ast.FuncLit:
			end(w.changes(n.Body), goesOn)
			return false // It may run later or never.
		case *ast.UnaryExpr:
			end(n.Op == token.AND && w.is(n.X), goesOn)
		case *ast.BlockStmt, *ast.CaseClause, *ast.CommClause:
			if n != root {
				return maybe(n)
			}
		case *ast.IfStmt:
			then(n.Init, n.Cond)
			return maybe(n.Body, n.Else)
		case *ast.ForStmt:
			then(n.Init, n.Cond)
			return maybe(n.Body, n.Post)
		case *ast.RangeStmt:
			t := w.q.Info.TypeOf(n.X).Underlying()
			if p, ok := t.(*types.Pointer); ok {
				t = p.Elem().Underlying()
			}
			if _, ok := t.(*types.Array); !ok || n.Value != nil {
				id, _ := n.Value.(*ast.Ident)
				end(ok && w.is(n.X) && (id == nil || id.Name != "_"), reads)
				then(n.X)
			}
			end(w.is(n.Key) || w.is(n.Value), goesOn)
			return maybe(n.Body)
		case *ast.SwitchStmt:
			then(n.Init, n.Tag)
			for _, s := range n.Body.List {
				if list := s.(*ast.CaseClause).List; len(list) > 0 {
					then(list[0]) // Go always gets to the first one.
					break
				}
			}
			return maybe(n.Body)
		case *ast.BinaryExpr:
			if n.Op == token.LAND || n.Op == token.LOR {
				then(n.X)
				return maybe(n.Y)
			}
		case *ast.StarExpr:
			end(w.is(n.X), reads)
		case *ast.IndexExpr:
			end(w.is(n.X), reads)
		case *ast.SliceExpr:
			end(w.is(n.X), reads)
		case *ast.SelectorExpr:
			if s := w.q.Info.Selections[n]; s != nil && w.is(n.X) {
				end(s.Kind() == types.FieldVal || copies(s), reads)
			}
		case *ast.CallExpr:
			if o, ok := w.callee(n).(*types.Builtin); ok {
				switch o.Name() {
				case "Sizeof", "Alignof", "Offsetof":
					return false // Go only looks at the type.
				}
			}
			then(n.Fun)
			for _, e := range n.Args {
				then(e)
			}
			w.passes(n, end)
			return false
		case *ast.ExprStmt:
			then(n.X)
			end(w.shows(n.X), goesOn)
			return false
		case *ast.AssignStmt:
			for _, e := range n.Rhs {
				then(e)
			}
			for i, e := range n.Lhs {
				if id, ok := ast.Unparen(e).(*ast.Ident); !ok {
					then(e)
				} else if o := w.q.Info.Defs[id]; o != nil && len(n.Lhs) == len(n.Rhs) && w.is(n.Rhs[i]) {
					w.same[o] = true
					continue
				}
				end(w.is(e) || w.global(e), goesOn)
			}
			return false
		case *ast.IncDecStmt:
			then(n.X)
			end(w.global(n.X), goesOn)
		case *ast.GoStmt:
			then(n.Call)
			end(true, goesOn)
		case *ast.DeferStmt:
			then(n.Call)
			end(true, goesOn) // It can recover.
		case *ast.ReturnStmt:
			for _, e := range n.Results {
				then(e)
			}
			end(true, goesOn)
		case *ast.BranchStmt:
			end(n.Tok == token.GOTO, goesOn)
		}
		return true
	})
	return
}

// callee is the function in a call, if its name says which one it is.
func (w nilWalk) callee(call *ast.CallExpr) types.Object {
	fun := ast.Unparen(call.Fun)
	if x, ok := fun.(*ast.IndexExpr); ok {
		fun = x.X
	}
	switch fun := fun.(type) {
	case *ast.Ident:
		return w.q.Info.Uses[fun]
	case *ast.SelectorExpr:
		return w.q.Info.Uses[fun.Sel]
	}
	return nil
}

// passes looks into a function that gets the pointer.
func (w nilWalk) passes(call *ast.CallExpr, end func(bool, int)) {
	switch o := w.callee(call).(type) {
	case *types.Builtin:
		end(o.Name() == "panic", reads) // This also makes fmt print <nil>.
	case *types.Func:
		m, args := o.Origin(), call.Args
		if sel, ok := ast.Unparen(call.Fun).(*ast.SelectorExpr); ok && w.q.Info.Selections[sel] != nil {
			s, self := w.q.Info.Selections[sel], sel.X
			if s.Kind() == types.MethodExpr { // (*T).m(p) is p.m().
				self, args = args[0], args[1:]
			}
			end(w.is(self) && w.c.needsValue(s, w.known), reads)
		}
		params := m.Signature().Params()
		for i, e := range args {
			if w.is(e) && (i < params.Len()-1 || i < params.Len() && !m.Signature().Variadic()) {
				end(w.c.readsFirst(m, params.At(i), w.known), reads)
			}
		}
	}
}

// shows says whether a call on its own line can do something that others see. A
// method of a local variable, such as a strings.Builder, only changes that.
func (w nilWalk) shows(e ast.Expr) bool {
	call, ok := ast.Unparen(e).(*ast.CallExpr)
	if !ok {
		return true
	}
	sel, ok := ast.Unparen(call.Fun).(*ast.SelectorExpr)
	if !ok || w.q.Info.Selections[sel] == nil {
		return true
	}
	id, ok := ast.Unparen(sel.X).(*ast.Ident)
	if !ok || w.global(id) {
		return true
	}
	_, pointer := w.q.Info.TypeOf(id).Underlying().(*types.Pointer)
	return pointer || types.IsInterface(w.q.Info.TypeOf(id))
}
