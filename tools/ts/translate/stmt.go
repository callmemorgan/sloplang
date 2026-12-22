package main

import (
	"fmt"
	"go/ast"
	"go/token"
	"go/types"
	"strings"
)

// stmts reports whether control never reaches the end of the list.
func (f *fn) stmts(list []ast.Stmt) bool {
	for _, s := range list {
		if f.stmt(s, "") {
			return true
		}
	}
	return false
}

// block writes the statements between braces that the caller supplies.
func (f *fn) block(list []ast.Stmt) bool {
	done := false
	n := len(f.out)
	f.push()
	done = f.stmts(list)
	if len(f.out) == n {
		f.line("()")
	} else if strings.HasPrefix(strings.TrimSpace(f.out[len(f.out)-1]), "let ") {
		f.line("()")
	}
	f.pop()
	return done
}

func (f *fn) stmt(s ast.Stmt, label string) bool {
	switch s := s.(type) {
	case nil, *ast.EmptyStmt:
	case *ast.ExprStmt:
		return f.exprStmt(s)
	case *ast.AssignStmt:
		f.assignment(s)
	case *ast.IncDecStmt:
		op := token.ADD
		if s.Tok == token.DEC {
			op = token.SUB
		}
		p := f.steady(f.place(s.X))
		v := f.load(p)
		one := "1"
		if v.r.k == kReal {
			one = "1.0"
		}
		f.save(p, f.arith(s, op, v, ex{s: one, p: pAtom, lit: true, r: v.r}))
	case *ast.DeclStmt:
		f.declaration(s.Decl.(*ast.GenDecl))
	case *ast.BlockStmt:
		f.line("{")
		done := f.block(s.List)
		f.line("}")
		return done
	case *ast.IfStmt:
		return f.ifStmt(s)
	case *ast.ReturnStmt:
		f.returnStmt(s)
		return true
	case *ast.ForStmt:
		f.forStmt(s, label)
		return s.Cond == nil && !breaks(s.Body, label)
	case *ast.RangeStmt:
		return f.rangeStmt(s, label)
	case *ast.SwitchStmt:
		return f.switchStmt(s, label)
	case *ast.TypeSwitchStmt:
		return f.typeSwitch(s, label)
	case *ast.LabeledStmt:
		return f.stmt(s.Stmt, s.Label.Name)
	case *ast.BranchStmt:
		return f.branch(s)
	case *ast.DeferStmt:
		c := f.thunk(s.Call)
		f.line("push_defer(%s,%s)", f.defers, c.s)
	case *ast.SendStmt:
		t := f.typeOf(s.Chan).Underlying().(*types.Chan).Elem()
		v := f.operands(func() ex { return f.expr(s.Chan) }, func() ex { return f.to(s.Value, t) })
		if v[1].lit {
			v[1] = f.typed(v[1])
		}
		sent, r := f.spill(v[1], "sent"), f.c.rep(t)
		at := f.fresh("put")
		f.line("let %s=channel_put(%s,%d)", at, v[0].s, r.size)
		f.stmtLine(f.c.store(r, at, sent.s))
	case *ast.GoStmt:
		// There is one thread, so the work happens now.
		f.stmtLine(f.expr(s.Call).s)
	default:
		f.line("trap(%s)", quote(f.bad(s, "statement %T", s)))
	}
	return false
}

func (f *fn) exprStmt(s *ast.ExprStmt) bool {
	if call, ok := ast.Unparen(s.X).(*ast.CallExpr); ok && builtin(f.q.Info, call.Fun, "panic") && f.throw(call) {
		return true
	}
	if call, ok := ast.Unparen(s.X).(*ast.CallExpr); ok {
		// Nothing in Slop ends the program from deep inside, but main can
		// return after os.Exit has stored the code.
		if sel, ok := ast.Unparen(call.Fun).(*ast.SelectorExpr); ok && f.name == f.c.entry && f.defers == "" {
			if o := f.q.Info.Uses[sel.Sel]; o != nil && o.Pkg() != nil && o.Pkg().Path() == "os" && o.Name() == "Exit" {
				v := f.expr(call.Args[0])
				f.line("word_set(self.h,43,usize(%s)+1)", v.s)
				f.line("return ()")
				return true
			}
		}
	}
	v := f.expr(s.X)
	if v.r == nil || v.r.k == kUnit {
		if v.s != "()" {
			f.line("%s", v.s)
		}
	} else {
		f.discard(v)
	}
	if call, ok := ast.Unparen(s.X).(*ast.CallExpr); ok {
		if id, ok := ast.Unparen(call.Fun).(*ast.Ident); ok {
			if b, ok := f.q.Info.Uses[id].(*types.Builtin); ok && b.Name() == "panic" {
				f.leave()
				return true
			}
		}
	}
	return false
}

// leave ends a path that cannot continue, with any value.
func (f *fn) leave() {
	if f.yield != nil {
		f.line("return false")
	} else if f.res.k == kUnit {
		f.line("return ()")
	} else {
		f.line("return %s", f.c.zero(f.res))
	}
}

func (f *fn) declaration(d *ast.GenDecl) {
	if d.Tok != token.VAR {
		return
	}
	for _, sp := range d.Specs {
		s := sp.(*ast.ValueSpec)
		if len(s.Values) == 1 && len(s.Names) > 1 {
			f.define(s.Names, f.tuple(s.Values[0]), f.tupleTypes(s.Values[0]))
			continue
		}
		var vs []ex
		for i, n := range s.Names {
			o := f.q.Info.Defs[n]
			if len(s.Values) == 0 {
				vs = append(vs, f.zeroEx(f.objType(o)))
			} else {
				t := f.typeOf(s.Values[i])
				if o != nil {
					t = f.objType(o)
				}
				vs = append(vs, f.to(s.Values[i], t))
			}
		}
		for i, n := range s.Names {
			if n.Name == "_" {
				f.discard(vs[i])
			} else {
				f.declare(f.q.Info.Defs[n], vs[i])
			}
		}
	}
}

// tuple evaluates an expression that gives several results.
func (f *fn) tuple(e ast.Expr) ex {
	switch x := ast.Unparen(e).(type) {
	case *ast.IndexExpr:
		if _, ok := f.typeOf(x.X).Underlying().(*types.Map); ok {
			return f.mapGet(f.place(x), true)
		}
	case *ast.TypeAssertExpr:
		return f.assert(x, true)
	}
	return f.expr(e)
}

func (f *fn) tupleTypes(e ast.Expr) []types.Type {
	x := ast.Unparen(e)
	t := f.typeOf(e)
	if tup, ok := t.(*types.Tuple); ok {
		var out []types.Type
		for i := 0; i < tup.Len(); i++ {
			out = append(out, tup.At(i).Type())
		}
		return out
	}
	if a, ok := x.(*ast.TypeAssertExpr); ok {
		t = f.c.subst(f.q.Info.Types[a.Type].Type, f.e)
	}
	return []types.Type{t, types.Typ[types.Bool]}
}

func (f *fn) define(names []*ast.Ident, v ex, ts []types.Type) {
	t := f.spill(v, "r")
	for i, n := range names {
		if n.Name == "_" {
			continue
		}
		x := atom(t.s+"."+string(rune('a'+i)), 0, f.c.rep(ts[i]))
		if o := f.q.Info.Defs[n]; o != nil {
			x = f.convert(x, ts[i], f.objType(o))
			f.declareCopy(o, x)
		} else {
			p := f.place(n)
			f.save(p, f.convert(x, ts[i], p.t))
		}
	}
}

// declareCopy names a part of a result, unless the part itself will do.
func (f *fn) declareCopy(o types.Object, v ex) { f.declare(o, ex{s: v.s, p: v.p, st: 1, r: v.r}) }

func (f *fn) assignment(s *ast.AssignStmt) {
	if s.Tok != token.ASSIGN && s.Tok != token.DEFINE {
		op := map[token.Token]token.Token{token.ADD_ASSIGN: token.ADD, token.SUB_ASSIGN: token.SUB, token.MUL_ASSIGN: token.MUL,
			token.QUO_ASSIGN: token.QUO, token.REM_ASSIGN: token.REM, token.AND_ASSIGN: token.AND, token.OR_ASSIGN: token.OR,
			token.XOR_ASSIGN: token.XOR, token.SHL_ASSIGN: token.SHL, token.SHR_ASSIGN: token.SHR, token.AND_NOT_ASSIGN: token.AND_NOT}[s.Tok]
		p := f.steady(f.place(s.Lhs[0]))
		v := f.operands(func() ex { return f.load(p) }, func() ex { return f.expr(s.Rhs[0]) })
		f.save(p, f.arith(s, op, v[0], v[1]))
		return
	}
	if len(s.Rhs) == 1 && len(s.Lhs) > 1 {
		if s.Tok == token.DEFINE {
			var ids []*ast.Ident
			for _, l := range s.Lhs {
				ids = append(ids, l.(*ast.Ident))
			}
			f.define(ids, f.tuple(s.Rhs[0]), f.tupleTypes(s.Rhs[0]))
			return
		}
		ts := f.tupleTypes(s.Rhs[0])
		var ps []place
		for _, l := range s.Lhs {
			ps = append(ps, f.steady(f.place(l)))
		}
		t := f.spill(f.tuple(s.Rhs[0]), "r")
		for i, p := range ps {
			if p.kind == nowhere {
				continue
			}
			f.save(p, f.convert(atom(t.s+"."+string(rune('a'+i)), 0, f.c.rep(ts[i])), ts[i], p.t))
		}
		return
	}
	if len(s.Lhs) == 1 {
		f.assignOne(s.Lhs[0], s.Rhs[0])
		return
	}
	// Parallel assignment reads everything before it writes anything.
	var ps []place
	for _, l := range s.Lhs {
		if id, ok := l.(*ast.Ident); ok && f.q.Info.Defs[id] != nil {
			ps = append(ps, place{kind: nowhere})
			continue
		}
		ps = append(ps, f.steady(f.place(l)))
	}
	var vs []ex
	for i, r := range s.Rhs {
		t := f.typeOf(r)
		if id, ok := s.Lhs[i].(*ast.Ident); ok && f.q.Info.Defs[id] != nil {
			t = f.objType(f.q.Info.Defs[id])
		} else if ps[i].kind != nowhere {
			t = ps[i].t
		}
		v := f.to(r, t)
		if v.st > 0 {
			v = f.spill(v, "v")
		}
		vs = append(vs, v)
	}
	for i, l := range s.Lhs {
		if id, ok := l.(*ast.Ident); ok && f.q.Info.Defs[id] != nil {
			f.declare(f.q.Info.Defs[id], vs[i])
			continue
		}
		f.save(ps[i], vs[i])
	}
}

func (f *fn) assignOne(l, r ast.Expr) {
	if id, ok := l.(*ast.Ident); ok {
		if o := f.q.Info.Defs[id]; o != nil {
			f.declare(o, f.to(r, f.objType(o)))
			return
		}
		if id.Name == "_" {
			f.discard(f.expr(r))
			return
		}
	}
	var p place
	st := star(l)
	v := f.operands(func() ex { p = f.place(l); return f.placeKey(p) }, func() ex {
		if p.kind == nowhere {
			return f.expr(r)
		}
		if st && p.kind == atHeap && p.r.k == kStruct {
			if cl, ok := ast.Unparen(r).(*ast.CompositeLit); ok {
				return f.composite(cl, p.t)
			}
		}
		return f.to(r, p.t)
	})
	if v[0].s != "" && p.kind == atHeap {
		p.v = v[0]
	} else if p.kind == inMap && v[0].s != f.placeKey(p).s {
		// The map or key moved to a variable. Both have to.
		f.bad(l, "map assignment that needs statements")
	}
	f.save(p, v[1])
}

func star(e ast.Expr) bool {
	_, ok := ast.Unparen(e).(*ast.StarExpr)
	return ok
}

func (f *fn) placeKey(p place) ex {
	switch p.kind {
	case atHeap:
		return p.v
	case inMap:
		// Steady operands need no spilling, so ask for that when they are not.
		return ex{s: p.m.s + "\x00" + p.k.s, st: 0}
	}
	return ex{}
}

func (f *fn) ifStmt(s *ast.IfStmt) bool {
	if s.Init != nil {
		f.stmt(s.Init, "")
	}
	f.line("if %s {", f.cond(s.Cond).s)
	done := f.block(s.Body.List)
	return f.elseStmt(s.Else) && done
}

// elseStmt closes the branch before it. It reports whether the rest leaves.
func (f *fn) elseStmt(s ast.Stmt) bool {
	switch s := s.(type) {
	case *ast.BlockStmt:
		if len(s.List) == 0 {
			break
		}
		f.line("} else {")
		done := f.block(s.List)
		f.line("}")
		return done
	case *ast.IfStmt:
		if s.Init != nil {
			f.line("} else {")
			f.push()
			done := f.ifStmt(s)
			f.pop()
			f.line("}")
			return done
		}
		var c ex
		lines, scope := f.sub(func() { c = f.cond(s.Cond) })
		if len(lines) == 0 {
			f.line("} else if %s {", c.s)
			done := f.block(s.Body.List)
			return f.elseStmt(s.Else) && done
		}
		f.line("} else {")
		f.resume(lines, scope)
		f.line("if %s {", c.s)
		done := f.block(s.Body.List)
		done = f.elseStmt(s.Else) && done
		f.pop()
		f.line("}")
		return done
	}
	f.line("}")
	return false
}

func (f *fn) returnStmt(s *ast.ReturnStmt) {
	if f.yield != nil {
		f.yieldReturn(s)
		return
	}
	res := f.sigResults()
	var v ex
	switch {
	case f.res.k == kUnit:
		f.runDefers()
		f.line("return ()")
		return
	case len(s.Results) == 0:
		if f.defers != "" {
			f.runDefers()
		}
		v = f.namedResult()
		f.line("return %s", v.s)
		return
	}
	v = f.resultValue(s, res)
	if f.defers != "" {
		if f.named != nil {
			// Deferred functions can change the named results.
			t := f.spill(v, "r")
			for i, o := range f.named {
				x := t.s
				if len(f.named) > 1 {
					x += "." + string(rune('a'+i))
				}
				f.save(f.placeOf(o), atom(x, 1, f.vars[o].r))
			}
			f.runDefers()
			f.line("return %s", f.namedResult().s)
			return
		}
		if v.lit {
			v = f.typed(v)
		}
		v = f.spill(v, "r")
		f.runDefers()
	}
	f.line("return %s", v.s)
}

func (f *fn) sigResults() []types.Type {
	var out []types.Type
	for i := 0; i < f.sig.Results().Len(); i++ {
		out = append(out, f.objType(f.sig.Results().At(i)))
	}
	return out
}

func (f *fn) resultValue(s *ast.ReturnStmt, res []types.Type) ex {
	if len(s.Results) == 1 && len(res) > 1 {
		ts := f.tupleTypes(s.Results[0])
		v := f.tuple(s.Results[0])
		same := v.r == f.res
		for i := range ts {
			same = same && isIface(ts[i]) == isIface(res[i])
		}
		if same {
			return v
		}
		t := f.spill(v, "r")
		var parts []string
		for i := range res {
			parts = append(parts, f.convert(atom(t.s+"."+string(rune('a'+i)), 0, f.c.rep(ts[i])), ts[i], res[i]).s)
		}
		return ex{s: f.c.typeName(f.res) + "(" + strings.Join(parts, ",") + ")", p: pAtom, st: 1, r: f.res}
	}
	var fs []func() ex
	for i, r := range s.Results {
		fs = append(fs, func() ex { return f.to(r, res[i]) })
	}
	vs := f.operands(fs...)
	if len(vs) == 1 {
		return vs[0]
	}
	return ex{s: f.c.typeName(f.res) + "(" + joinEx(vs) + ")", p: pAtom, st: worst(vs...), r: f.res}
}

func (f *fn) placeOf(o types.Object) place {
	l := f.vars[o]
	if l.boxed {
		return place{kind: atHeap, v: atom(l.name, 0, repPtr), i: -1, r: l.r, t: f.objType(o)}
	}
	return place{kind: asLocal, l: l, r: l.r, t: f.objType(o)}
}

func (f *fn) namedResult() ex {
	var vs []ex
	for _, o := range f.named {
		vs = append(vs, f.load(f.placeOf(o)))
	}
	if len(vs) == 1 {
		return vs[0]
	}
	return ex{s: f.c.typeName(f.res) + "(" + joinEx(vs) + ")", p: pAtom, st: 1, r: f.res}
}

const forever = "9223372036854775807"

// breaks reports whether a loop's body leaves the loop itself.
func breaks(b *ast.BlockStmt, label string) bool {
	found := false
	var walk func(n ast.Node, inner bool)
	walk = func(n ast.Node, inner bool) {
		ast.Inspect(n, func(m ast.Node) bool {
			if m == n || m == nil || found {
				return !found
			}
			switch m := m.(type) {
			case *ast.FuncLit:
				return false
			case *ast.ForStmt, *ast.RangeStmt, *ast.SwitchStmt, *ast.TypeSwitchStmt, *ast.SelectStmt:
				walk(m, true)
				return false
			case *ast.BranchStmt:
				if m.Tok == token.BREAK && (m.Label == nil && !inner || m.Label != nil && m.Label.Name == label) {
					found = true
				}
			}
			return true
		})
	}
	walk(b, false)
	return found
}

func (f *fn) enter(l *loop) {
	f.loops = append(f.loops, l)
	l.flagLine = len(f.out)
	l.flagInd = f.ind
}

// flagFor gives the variable an inner loop sets to leave an outer one.
func (f *fn) flagFor(l *loop) string {
	if l.flag == "" {
		l.flag = f.fresh("leave")
		// Every scope inside has to avoid the name, so the outermost holds it.
		for i := range f.scopes {
			if i < len(f.scopes)-1 {
				f.scopes[i][l.flag] = true
			}
		}
	}
	return l.flag
}

// loopBody writes the inside of a Slop loop, then what its flag asks for.
func (f *fn) loopBody(l *loop, before func(), body []ast.Stmt) bool {
	f.push()
	f.loops = append(f.loops, l)
	start := len(f.out)
	before()
	done := f.stmts(body)
	if !done && l.post != nil {
		l.post()
	}
	if len(f.out) == start {
		f.line("()")
	}
	if strings.HasPrefix(strings.TrimSpace(f.out[len(f.out)-1]), "let ") {
		f.line("()")
	}
	if l.flag != "" {
		f.insert(start, "let mut "+l.flag+"=0")
	}
	f.loops = f.loops[:len(f.loops)-1]
	f.pop()
	return done
}

// after follows an inner loop with the exits that it asked its outer loops for.
func (f *fn) after() {
	for i, l := range f.loops {
		if l.flag == "" || !l.brk && !l.cnt {
			continue
		}
		if i < len(f.loops)-1 {
			f.line("if %s!=0 { break }", l.flag)
			continue
		}
		if l.brk {
			f.line("if %s==1 { break }", l.flag)
		}
		if l.cnt {
			if l.isLoop {
				f.line("if %s==2 {", l.flag)
				f.ind++
				if l.post != nil {
					l.post()
				}
				f.line("continue")
				f.ind--
				f.line("}")
			}
		}
	}
}

func (f *fn) branch(s *ast.BranchStmt) bool {
	switch s.Tok {
	case token.BREAK, token.CONTINUE:
		cont := s.Tok == token.CONTINUE
		k := -1
		for i := len(f.loops) - 1; i >= 0; i-- {
			l := f.loops[i]
			if s.Label != nil {
				if l.label == s.Label.Name && (!cont || l.isLoop) {
					k = i
					break
				}
			} else if l.isLoop || !cont && l.isSwitch {
				k = i
				break
			}
		}
		if k < 0 {
			if f.yield != nil {
				f.yieldBranch(s, cont)
				return true
			}
			f.line("trap(%s)", quote(f.bad(s, "%s without a loop", s.Tok)))
			return true
		}
		l := f.loops[k]
		if k == len(f.loops)-1 {
			if cont {
				if l.post != nil {
					l.post()
				}
				f.line("continue")
			} else {
				f.line("break")
			}
			return true
		}
		flag := f.flagFor(l)
		if cont {
			l.cnt = true
			f.line("%s=2", flag)
		} else {
			l.brk = true
			f.line("%s=1", flag)
		}
		f.line("break")
		return true
	case token.FALLTHROUGH:
		return false
	}
	f.line("trap(%s)", quote(f.bad(s, "%s", s.Tok)))
	return true
}

func (f *fn) forStmt(s *ast.ForStmt, label string) {
	if s.Init != nil {
		f.stmt(s.Init, "")
	}
	// A captured loop variable is a new one each time round.
	type carried struct {
		o     types.Object
		outer *lvar
	}
	var cs []carried
	if a, ok := s.Init.(*ast.AssignStmt); ok && a.Tok == token.DEFINE && !f.q.Old {
		for _, l := range a.Lhs {
			o := f.q.Info.Defs[l.(*ast.Ident)]
			if lv := f.vars[o]; o != nil && lv != nil && lv.boxed && f.use[o].captured {
				cs = append(cs, carried{o, lv})
			}
		}
	}
	l := &loop{label: label, isLoop: true}
	back := func() {
		for _, c := range cs {
			in := f.vars[c.o]
			f.stmtLine(f.c.store(in.r, c.outer.name, f.c.load(in.r, in.name)))
		}
	}
	if s.Post != nil || len(cs) > 0 {
		l.post = func() {
			back()
			saved := map[types.Object]*lvar{}
			for _, c := range cs {
				saved[c.o] = f.vars[c.o]
				f.vars[c.o] = c.outer
			}
			if s.Post != nil {
				f.stmt(s.Post, "")
			}
			for _, c := range cs {
				f.vars[c.o] = saved[c.o]
			}
		}
	}
	t := f.fresh("turn")
	f.line("for %s in 0..%s {", t, forever)
	f.loopBody(l, func() {
		if s.Cond != nil {
			c := f.cond(s.Cond)
			f.line("if %s { break }", not(c))
		}
		for _, c := range cs {
			n := f.fresh(c.o.Name())
			f.line("let %s=%s(%s)", n, f.c.boxer(c.outer.r), f.c.load(c.outer.r, c.outer.name))
			f.vars[c.o] = &lvar{name: n, r: c.outer.r, boxed: true}
		}
	}, s.Body.List)
	for _, c := range cs {
		f.vars[c.o] = c.outer
	}
	f.line("}")
	f.after()
}

func not(c ex) string {
	if strings.HasPrefix(c.s, "!") && c.p == pUn {
		return c.s[1:]
	}
	return "!" + c.at(pUn)
}

// direct names the library function behind a loop such as
//
//	for i, x := range slices.Backward(list)
//
// when the loop can go over the list or map itself, without a closure.
func (f *fn) direct(s *ast.RangeStmt) string {
	call, ok := ast.Unparen(s.X).(*ast.CallExpr)
	if !ok || len(call.Args) != 1 {
		return ""
	}
	sel, ok := ast.Unparen(call.Fun).(*ast.SelectorExpr)
	if !ok {
		return ""
	}
	o, ok := f.q.Info.Uses[sel.Sel].(*types.Func)
	if !ok || o.Pkg() == nil {
		return ""
	}
	switch name := o.Pkg().Path() + "." + o.Name(); name {
	case "slices.Backward", "slices.All", "slices.Values", "maps.All", "maps.Keys", "maps.Values":
		return name
	}
	return ""
}

func (f *fn) rangeStmt(s *ast.RangeStmt, label string) bool {
	c := f.c
	how := f.direct(s)
	if how != "" {
		n := *s
		n.X = ast.Unparen(s.X).(*ast.CallExpr).Args[0]
		if strings.HasSuffix(how, ".Values") {
			n.Key, n.Value = nil, s.Key
		}
		s = &n
	}
	t := f.typeOf(s.X)
	if p, ok := t.Underlying().(*types.Pointer); ok {
		if _, ok := p.Elem().Underlying().(*types.Array); ok {
			t = p.Elem()
		}
	}
	// Before Go 1.22 all rounds of a loop shared its variables. That only
	// matters when something else can hold on to them.
	shared := map[types.Object]bool{}
	for _, e := range []ast.Expr{s.Key, s.Value} {
		if id, ok := e.(*ast.Ident); ok && f.q.Old && id.Name != "_" {
			if o := f.q.Info.Defs[id]; o != nil && f.use[o] != nil && (f.use[o].captured || f.use[o].addr) {
				if f.use[o].captured {
					f.use[o].assigns++
				}
				f.declare(o, f.zeroEx(f.objType(o)))
				shared[o] = true
			}
		}
	}
	bind := func(e ast.Expr, v ex, vt types.Type) {
		if e == nil {
			return
		}
		if id, ok := e.(*ast.Ident); ok {
			if id.Name == "_" {
				return
			}
			if o := f.q.Info.Defs[id]; shared[o] {
				f.save(f.placeOf(o), f.convert(v, vt, f.objType(o)))
				return
			} else if o != nil {
				f.declare(o, f.convert(v, vt, f.objType(o)))
				return
			}
		}
		p := f.place(e)
		f.save(p, f.convert(v, vt, p.t))
	}
	blank := func(e ast.Expr) bool {
		id, ok := e.(*ast.Ident)
		return e == nil || ok && id.Name == "_"
	}
	intT := types.Typ[types.Int]
	intR := c.rep(intT)
	l := &loop{label: label, isLoop: true}
	switch u := t.Underlying().(type) {
	case *types.Basic:
		if u.Info()&types.IsString != 0 {
			x := f.expr(s.X)
			if x.st > 0 || !isName(x.s) {
				x = f.spill(ex{s: x.s, p: x.p, st: 1, r: x.r}, "text")
			}
			at := f.fresh("next")
			f.line("let mut %s=0", at)
			f.line("for %s in 0..%s {", f.fresh("turn"), forever)
			f.loopBody(l, func() {
				f.line("if %s>=%s.len { break }", at, x.s)
				r := f.fresh("char")
				f.line("let %s=rune_at(%s,%s)", r, x.s, at)
				if !blank(s.Key) {
					bind(s.Key, ex{s: "isize(" + at + ")", p: pAtom, st: 1, r: intR}, intT)
				}
				f.line("%s=%s+%s.width", at, at, r)
				if !blank(s.Value) {
					bind(s.Value, atom(r+".code", 0, c.rep(types.Typ[types.Int32])), types.Typ[types.Int32])
				}
			}, s.Body.List)
			f.line("}")
			f.after()
			return false
		}
		// for i := range n
		x := f.toInt(f.expr(s.X), intR)
		k := f.fresh("k")
		f.line("for %s in 0..count(%s) {", k, x.s)
		f.loopBody(l, func() {
			if !blank(s.Key) {
				kt := f.typeOf(s.X)
				if o := f.q.Info.Defs[s.Key.(*ast.Ident)]; o != nil {
					kt = f.objType(o)
				}
				bind(s.Key, f.toInt(ex{s: k, p: pAtom, r: c.rep(types.Typ[types.Uint])}, c.rep(kt)), kt)
			}
		}, s.Body.List)
		f.line("}")
		f.after()
		return false
	case *types.Slice, *types.Array:
		var x ex
		var et types.Type
		n := ""
		if a, ok := u.(*types.Array); ok {
			et = a.Elem()
			n = fmt.Sprint(a.Len())
			if blank(s.Value) {
				x = atom("0", 0, repPtr)
			} else if _, isPtr := f.typeOf(s.X).Underlying().(*types.Pointer); isPtr {
				x = f.spill(f.expr(s.X), "list")
			} else {
				x = f.spill(f.address(f.place(s.X)), "list")
			}
		} else {
			et = u.(*types.Slice).Elem()
			x = f.expr(s.X)
			if x.st > 0 || !isName(x.s) {
				x = f.spill(ex{s: x.s, p: x.p, st: 1, r: x.r}, "list")
			}
			n = "count(" + x.s + ".len)"
			x.s += ".at"
		}
		er := c.elem(et)
		k := f.fresh("k")
		f.line("for %s in 0..%s {", k, n)
		f.loopBody(l, func() {
			if how == "slices.Backward" {
				back := f.fresh("k")
				f.line("let %s=%s-1-%s", back, n, k)
				k = back
			}
			if !blank(s.Key) {
				bind(s.Key, ex{s: "isize(" + k + ")", p: pAtom, r: intR}, intT)
			}
			if !blank(s.Value) {
				at := er.first(x.s) + "+" + k
				if _, ok := u.(*types.Slice); ok {
					at = x.s + "+" + k
				}
				if er.size != 1 {
					at += fmt.Sprintf("*%d", er.size)
				}
				if er.k == kArray {
					bind(s.Value, ex{s: "(" + at + ")", p: pAtom, st: 1, r: er}, et)
				} else {
					bind(s.Value, ex{s: c.load(er, at), p: pAtom, st: 1, r: c.rep(et)}, et)
				}
			}
		}, s.Body.List)
		f.line("}")
		f.after()
		return false
	case *types.Map:
		m := f.spill(f.expr(s.X), "map")
		k := f.fresh("entry")
		kr, vr := c.rep(u.Key()), c.rep(u.Elem())
		f.line("let mut %s=map_first(%s)", k, m.s)
		era := f.fresh("era")
		f.line("let mut %s=map_era(%s)", era, m.s)
		f.line("for %s in 0..%s {", f.fresh("turn"), forever)
		next := func() {
			f.line("if map_era(%s)!=%s {", m.s, era)
			f.line("  %s=map_moved(map_era(%s),%s,%s)", k, m.s, era, k)
			f.line("  %s=map_era(%s)", era, m.s)
			f.line("}")
			f.line("%s=map_next(%s,%s)", k, m.s, k)
		}
		l.post = next
		f.loopBody(l, func() {
			f.line("if %s==0 { break }", k)
			at := "map_entry(" + m.s + "," + k + ")"
			if !blank(s.Key) || !blank(s.Value) {
				e := f.fresh("at")
				f.line("let %s=%s", e, at)
				at = e
			}
			if !blank(s.Key) {
				bind(s.Key, ex{s: c.load(kr, at), p: pAtom, st: 1, r: kr}, u.Key())
			}
			if !blank(s.Value) {
				bind(s.Value, ex{s: c.load(vr, plus(at, kr.size)), p: pAtom, st: 1, r: vr}, u.Elem())
			}
		}, s.Body.List)
		f.line("}")
		f.after()
		return false
	case *types.Signature:
		return f.rangeFunc(s, u, label)
	}
	f.line("trap(%s)", quote(f.bad(s, "range over %s", t)))
	return false
}

func isName(s string) bool {
	for _, r := range s {
		if r != '_' && (r < '0' || r > '9') && (r < 'a' || r > 'z') && (r < 'A' || r > 'Z') {
			return false
		}
	}
	return s != ""
}

// rangeFunc turns the body into a function that says whether to go on. A cell
// tells the code after the loop why it stopped: 1 for break, 2 for return, and
// from 3 for the outer loops.
func (f *fn) rangeFunc(s *ast.RangeStmt, u *types.Signature, label string) bool {
	seq := f.spill(f.expr(s.X), "seq")
	ysig := u.Params().At(0).Type().Underlying().(*types.Signature)
	in := f.child()
	in.sig = f.sig
	in.res = f.res
	sig := f.fresh("signal")
	f.line("let %s=alloc(%d)", sig, 1+f.res.size)
	free := f.free(s.Body)
	for _, l := range []ast.Expr{s.Key, s.Value} {
		if l != nil && s.Tok == token.ASSIGN {
			for _, o := range f.free(l) {
				seen := false
				for _, p := range free {
					seen = seen || p == o
				}
				if !seen {
					free = append(free, o)
				}
			}
		}
	}
	args, reps, names := f.capture(in, free)
	args = append(args, sig)
	reps = append(reps, repPtr)
	y := &yield{parent: f, sig: in.fresh("signal")}
	y.labels = map[string]int{}
	in.yield = y
	i := len(f.c.funcs)
	f.c.funcs = append(f.c.funcs, "")
	off := 1
	for j := range free {
		in.line("let %s=%s", names[j], f.c.load(reps[j], plus("env", off)))
		off += reps[j].size
	}
	in.line("let %s=ptr_at(%s)", y.sig, plus("env", off))
	var b strings.Builder
	b.WriteString("fn " + in.name + "(self:G,env:usize")
	var ps []*rep
	for j, l := range []ast.Expr{s.Key, s.Value} {
		if j >= ysig.Params().Len() {
			break
		}
		pt := ysig.Params().At(j).Type()
		r := f.c.rep(pt)
		ps = append(ps, r)
		n := ""
		if id, ok := l.(*ast.Ident); ok && id.Name != "_" {
			n = in.fresh(id.Name + "_in")
			v := ex{s: n, p: pAtom, st: 1, r: r}
			if o := f.q.Info.Defs[id]; o != nil {
				in.declare(o, v)
			} else {
				in.save(in.place(id), v)
			}
		} else {
			n = in.fresh("unused")
		}
		b.WriteString("," + n + ":" + f.c.typeName(r))
	}
	if !in.stmts(s.Body.List) {
		in.line("return true")
	}
	in.line("true")
	in.out = append([]string{")->Bool = {"}, in.out...)
	f.c.funcs[i] = b.String() + strings.Join(in.out, "\n") + "\n}"
	cl := f.closureValue(in.name, args, reps, ps, repBool)
	f.line("%s(%s,%s)", f.c.dispatcher([]*rep{repPtr}, repUnit), seq.s, cl.s)
	if y.ret {
		if f.yield != nil {
			// Pass the return on to the function around this body.
			f.line("if ptr_at(%s)==2 {", sig)
			f.ind++
			if f.res.size > 0 {
				f.stmtLine(f.c.store(f.res, plus(f.yield.sig, 1), f.c.load(f.res, plus(sig, 1))))
			}
			f.line("put_ptr(%s,2)", f.yield.sig)
			f.line("return false")
			f.ind--
			f.line("}")
			f.yield.ret = true
		} else if f.res.k == kUnit {
			f.line("if ptr_at(%s)==2 {", sig)
			f.ind++
			f.runDefers()
			f.line("return ()")
			f.ind--
			f.line("}")
		} else {
			f.line("if ptr_at(%s)==2 {", sig)
			f.ind++
			v := f.load(place{kind: atHeap, v: ex{s: plus(sig, 1), p: pAdd, r: repPtr}, i: -1, r: f.res, t: types.Typ[types.Int]})
			v.r = f.res
			if f.defers != "" {
				v = f.spill(v, "r")
				f.runDefers()
			}
			f.line("return %s", v.s)
			f.ind--
			f.line("}")
		}
	}
	f.c.loader(repPtr)
	f.c.storer(repPtr)
	for i, b := range y.branches {
		f.line("if ptr_at(%s)==%d {", sig, i+3)
		f.ind++
		f.branch(b)
		f.ind--
		f.line("}")
	}
	return false
}

func (f *fn) yieldReturn(s *ast.ReturnStmt) {
	y := f.yield
	y.ret = true
	if len(s.Results) > 0 {
		v := f.resultValue(s, f.sigResults())
		f.stmtLine(f.c.store(f.res, y.sig+"+1", v.s))
	} else if f.res.k != kUnit {
		f.line("trap(%s)", quote(f.bad(s, "bare return in a loop over a function")))
	}
	f.line("put_ptr(%s,2)", y.sig)
	f.line("return false")
}

func (f *fn) yieldBranch(s *ast.BranchStmt, cont bool) {
	y := f.yield
	if s.Label == nil {
		if cont {
			f.line("return true")
		} else {
			f.line("put_ptr(%s,1)", y.sig)
			f.line("return false")
		}
		return
	}
	y.branches = append(y.branches, s)
	f.line("put_ptr(%s,%d)", y.sig, len(y.branches)+2)
	f.line("return false")
}

// thunk saves a call and its arguments for later.
func (f *fn) thunk(e *ast.CallExpr) ex {
	if lit, ok := ast.Unparen(e.Fun).(*ast.FuncLit); ok && len(e.Args) == 0 {
		return f.closure(lit)
	}
	fun := ast.Unparen(e.Fun)
	name := ""
	var fs []func() ex
	if id, ok := fun.(*ast.Ident); ok {
		if b, ok := f.q.Info.Uses[id].(*types.Builtin); ok && b.Name() == "close" {
			id := f.c.addClosure(nil, repUnit, "close_channel("+f.c.load(repPtr, "f+1")+")")
			return ex{s: f.c.closureMaker(id, "later_close", []*rep{repPtr}) + "(" + f.expr(e.Args[0]).s + ")", p: pAtom, st: 2, r: repPtr}
		}
	}
	sig, _ := f.typeOf(e.Fun).Underlying().(*types.Signature)
	if s, ok := fun.(*ast.SelectorExpr); ok && f.q.Info.Selections[s] != nil && f.q.Info.Selections[s].Kind() == types.MethodVal {
		fs = append(fs, func() ex {
			v, n := f.receiver(s)
			name = n
			return v
		})
	} else if n, ok := f.funcName(fun); ok {
		name = n
	} else if sig != nil {
		ps, r := f.c.sigReps(sig)
		name = f.c.dispatcher(ps, r)
		fs = append(fs, func() ex { return f.expr(fun) })
	} else {
		return atom(f.trapValue(e, "deferred %T", fun), 2, repPtr)
	}
	fs = append(fs, f.arguments(e, sig)...)
	vs := f.operands(fs...)
	var reps []*rep
	var args, loads []string
	off := 1
	for _, v := range vs {
		if v.lit {
			v = f.typed(v)
		}
		reps = append(reps, v.r)
		args = append(args, v.s)
		loads = append(loads, f.c.load(v.r, plus("f", off)))
		off += v.r.size
	}
	call := name + "(" + strings.Join(loads, ",") + ")"
	if sig.Results().Len() > 0 {
		call = "let unused=" + call
	}
	id := f.c.addClosure(nil, repUnit, call)
	return ex{s: f.c.closureMaker(id, "later_"+name, reps) + "(" + strings.Join(args, ",") + ")", p: pAtom, st: 2, r: repPtr}
}
