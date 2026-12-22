package main

import (
	"go/ast"
	"go/token"
	"go/types"
	"strings"
)

// Chains longer than this become separate tests, which nest no deeper.
const longChain = 24

type arm struct {
	conds []func() ex // nil for default
	bind  func()
	body  []ast.Stmt
}

func (f *fn) switchStmt(s *ast.SwitchStmt, label string) bool {
	if s.Init != nil {
		f.stmt(s.Init, "")
	}
	var tag ex
	var tt types.Type
	if s.Tag != nil {
		tt = f.typeOf(s.Tag)
		tag = f.expr(s.Tag)
		if tag.lit {
			tag = f.typed(tag)
		}
		if tag.st > 0 || !isName(tag.s) {
			tag = f.spill(ex{s: tag.s, p: tag.p, st: 1, r: tag.r}, "tag")
		}
	}
	var arms []arm
	for i, cl := range s.Body.List {
		cc := cl.(*ast.CaseClause)
		a := arm{body: fallen(s.Body.List, i)}
		for _, e := range cc.List {
			if s.Tag == nil {
				a.conds = append(a.conds, func() ex { return f.cond(e) })
				continue
			}
			a.conds = append(a.conds, func() ex {
				if f.isNil(e) {
					switch tag.r.k {
					case kSlice:
						return ex{s: tag.s + ".at==0", p: pCmp, st: tag.st, r: repBool}
					case kIface:
						return ex{s: tag.s + ".t==0", p: pCmp, st: tag.st, r: repBool}
					}
					return ex{s: tag.s + "==0", p: pCmp, st: tag.st, r: repBool}
				}
				et := f.typeOf(e)
				l, v := tag, f.expr(e)
				if isIface(tt) && !isIface(et) {
					v = f.convert(v, et, tt)
				} else if isIface(et) && !isIface(tt) {
					l = f.convert(tag, tt, et)
				}
				if v.r != nil && v.r.k == kBool {
					return ex{s: l.at(pAtom) + "==" + v.at(pAtom), p: pCmp, st: max(tag.st, v.st), r: repBool}
				}
				return ex{s: l.at(pCmp+1) + "==" + v.at(pCmp+1), p: pCmp, st: max(tag.st, v.st), r: repBool}
			})
		}
		arms = append(arms, a)
	}
	return f.arms(s.Body, arms, label)
}

// fallen joins a clause to the ones that it falls through to.
func fallen(cs []ast.Stmt, i int) []ast.Stmt {
	body := cs[i].(*ast.CaseClause).Body
	for n := len(body); n > 0 && i+1 < len(cs); n = len(body) {
		b, ok := body[n-1].(*ast.BranchStmt)
		if !ok || b.Tok != token.FALLTHROUGH {
			break
		}
		i++
		body = append(append([]ast.Stmt{}, body[:n-1]...), cs[i].(*ast.CaseClause).Body...)
	}
	return body
}

func (f *fn) arms(b *ast.BlockStmt, arms []arm, label string) bool {
	last := -1
	for i, a := range arms {
		if a.conds == nil {
			last = i
		}
	}
	var order []arm
	for i, a := range arms {
		if i != last {
			order = append(order, a)
		}
	}
	long := len(order) > longChain
	wrap := breaks(b, label)
	if long && !wrap {
		for _, a := range order {
			if !leaves(a.body) {
				wrap = true
			}
		}
	}
	if !wrap {
		return f.chain(order, last, arms, long)
	}
	l := &loop{label: label, isSwitch: true}
	f.line("for %s in 0..1 {", f.fresh("once"))
	f.push()
	f.loops = append(f.loops, l)
	start := len(f.out)
	n := len(f.out)
	if long {
		f.longChain(order, last, arms)
	} else {
		f.chain(order, last, arms, false)
	}
	if len(f.out) == n {
		f.line("()")
	}
	if l.flag != "" {
		f.insert(start, "let mut "+l.flag+"=0")
	}
	f.loops = f.loops[:len(f.loops)-1]
	f.pop()
	f.line("}")
	f.after()
	return false
}

// leaves is true when a clause surely ends in a return.
func leaves(body []ast.Stmt) bool {
	if len(body) == 0 {
		return false
	}
	_, ok := body[len(body)-1].(*ast.ReturnStmt)
	return ok
}

func (f *fn) armCond(a arm) ex {
	vs := f.operands(a.conds...)
	if len(vs) == 1 {
		return vs[0]
	}
	var parts []string
	for _, v := range vs {
		parts = append(parts, v.at(pLor+1))
	}
	return ex{s: strings.Join(parts, " || "), p: pLor, st: worst(vs...), r: repBool}
}

func (f *fn) armBody(a arm) bool {
	n := len(f.out)
	f.push()
	if a.bind != nil {
		a.bind()
	}
	done := f.stmts(a.body)
	if len(f.out) == n || strings.HasPrefix(strings.TrimSpace(f.out[len(f.out)-1]), "let ") {
		f.line("()")
	}
	f.pop()
	return done
}

func (f *fn) chain(order []arm, last int, all []arm, long bool) bool {
	if long {
		// Every clause returns, so plain tests in a row will do.
		for _, a := range order {
			c := f.armCond(a)
			f.line("if %s {", c.s)
			f.armBody(a)
			f.line("}")
		}
		if last >= 0 {
			a := all[last]
			if a.bind != nil {
				a.bind()
			}
			return f.stmts(a.body)
		}
		return false
	}
	closers := 0
	done := last >= 0
	for i, a := range order {
		if i > 0 {
			var c ex
			lines, scope := f.sub(func() { c = f.armCond(a) })
			if len(lines) == 0 {
				f.line("} else if %s {", c.s)
			} else {
				f.line("} else {")
				f.resume(lines, scope)
				closers++
				f.line("if %s {", c.s)
			}
		} else {
			f.line("if %s {", f.armCond(a).s)
		}
		done = f.armBody(a) && done
	}
	if last >= 0 {
		a := all[last]
		if len(order) == 0 {
			f.line("{")
			done = f.armBody(a)
			f.line("}")
			return done
		}
		if len(a.body) > 0 {
			f.line("} else {")
			done = f.armBody(a) && done
		} else {
			done = false
		}
	}
	if len(order) > 0 {
		f.line("}")
	}
	for ; closers > 0; closers-- {
		f.pop()
		f.line("}")
	}
	return done
}

func (f *fn) longChain(order []arm, last int, all []arm) {
	for _, a := range order {
		c := f.armCond(a)
		f.line("if %s {", c.s)
		if !f.armBody(a) {
			f.line("  break")
		}
		f.line("}")
	}
	if last >= 0 {
		a := all[last]
		if a.bind != nil {
			a.bind()
		}
		f.stmts(a.body)
	}
}

func (f *fn) typeSwitch(s *ast.TypeSwitchStmt, label string) bool {
	if s.Init != nil {
		f.stmt(s.Init, "")
	}
	var x ast.Expr
	switch a := s.Assign.(type) {
	case *ast.ExprStmt:
		x = a.X.(*ast.TypeAssertExpr).X
	case *ast.AssignStmt:
		x = a.Rhs[0].(*ast.TypeAssertExpr).X
	}
	v := f.expr(x)
	if v.st > 0 || !isName(v.s) {
		v = f.spill(ex{s: v.s, p: v.p, st: 1, r: v.r}, "x")
	}
	xt := f.typeOf(x)
	var arms []arm
	for _, cl := range s.Body.List {
		cc := cl.(*ast.CaseClause)
		a := arm{body: cc.Body}
		var only types.Type
		for _, e := range cc.List {
			if f.isNil(e) {
				a.conds = append(a.conds, func() ex { return ex{s: v.s + ".t==0", p: pCmp, r: repBool} })
				continue
			}
			t := f.c.subst(f.q.Info.Types[e].Type, f.e)
			only = t
			a.conds = append(a.conds, func() ex {
				if isIface(t) {
					return ex{s: f.c.assertName(t) + "(" + v.s + ".t)", p: pAtom, r: repBool}
				}
				return ex{s: v.s + ".t==" + f.c.typeNumber(t), p: pCmp, r: repBool}
			})
		}
		if o := f.q.Info.Implicits[cl]; o != nil {
			a.bind = func() {
				if len(cc.List) == 1 && only != nil && !isIface(only) {
					r := f.c.rep(only)
					st := 1
					f.declare(o, ex{s: f.c.unbox(r, v.s+".v"), p: pCmp, st: st, r: r})
					return
				}
				f.declare(o, ex{s: v.s, p: pAtom, st: 1, r: repIface})
			}
		}
		arms = append(arms, a)
	}
	_ = xt
	return f.arms(s.Body, arms, label)
}
