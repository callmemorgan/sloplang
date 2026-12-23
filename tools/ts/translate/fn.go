package main

import (
	"fmt"
	"go/ast"
	"go/token"
	"go/types"
	"regexp"
	"sort"
	"strings"
)

// usage says how a declaration treats each of its variables.
type usage struct {
	assigns  int
	addr     bool
	captured bool
	fields   bool // some field is assigned
	inArray  bool // that field is an array, holds one or is in one
	loop     bool // declared by a three part loop
	home     ast.Node
	lits     []*ast.FuncLit  // the literals that capture it
	inRange  bool            // captured by the body of a loop over a function
	whole    bool            // used as a value, not only through its parts
	returned bool            // by a return, or as a named result
	clause   *ast.CaseClause // of the type switch that declares it
}

type lvar struct {
	name  string
	r     *rep
	boxed bool // name holds an address
	mut   bool
}

type loop struct {
	label    string
	isLoop   bool // `continue` can mean this one
	isSwitch bool
	post     func()
	flag     string // set when an inner loop has to leave through this one
	flagLine int
	flagInd  int
	brk, cnt bool
}

// yield replaces `return` in a loop body that has become a function.
type yield struct {
	parent *fn
	sig    string // address of the signal
	label  string // of the loop
	ret    bool
	later  []ast.Stmt // these run after the loop
}

type fn struct {
	c      *ctx
	q      *pkg
	e      env
	name   string
	out    []string
	ind    int
	scopes []map[string]bool
	given  map[string]bool // every name so far
	vars   map[types.Object]*lvar
	use    map[types.Object]*usage
	loops  []*loop
	sig    *types.Signature
	named  []types.Object
	res    *rep
	defers string
	yield  *yield
	nlit   *int
	// asNumber is true inside a conversion to uintptr.
	asNumber bool
	root     ast.Node      // the declaration or literal that this function comes from
	frame    int           // words of stack frame
	going    *ast.CallExpr // the call of a go statement
}

func (f *fn) line(format string, args ...any) {
	s := format
	if len(args) > 0 {
		s = fmt.Sprintf(format, args...)
	}
	f.out = append(f.out, strings.Repeat("  ", f.ind)+s)
}

func (f *fn) insert(at int, s string) {
	f.out = append(f.out, "")
	copy(f.out[at+1:], f.out[at:])
	f.out[at] = strings.Repeat("  ", f.ind) + s
}

func (f *fn) push() { f.scopes = append(f.scopes, map[string]bool{}); f.ind++ }
func (f *fn) pop()  { f.scopes = f.scopes[:len(f.scopes)-1]; f.ind-- }

func (f *fn) active(n string) bool {
	for _, s := range f.scopes {
		if s[n] {
			return true
		}
	}
	return false
}

func (f *fn) fresh(want string) string { return f.pick(want, f.active) }

// early names a variable that goes in front of code that is already written.
// Slop has no shadowing, so a block in there must not use the name either.
func (f *fn) early(want string) string {
	return f.pick(want, func(n string) bool { return f.given[n] || f.active(n) })
}

func (f *fn) pick(want string, taken func(string) bool) string {
	want = slopName(want)
	if want == "_" {
		want = "unused"
	}
	n := want
	for i := 1; taken(n); i++ {
		n = fmt.Sprintf("%s%d", want, i)
	}
	f.scopes[len(f.scopes)-1][n] = true
	if f.given == nil {
		f.given = map[string]bool{}
	}
	f.given[n] = true
	return n
}

func (f *fn) typeOf(e ast.Expr) types.Type {
	t := f.q.Info.TypeOf(e)
	if t == nil {
		return types.Typ[types.Int]
	}
	return f.c.subst(t, f.e)
}

func (f *fn) objType(o types.Object) types.Type { return f.c.subst(o.Type(), f.e) }

func (f *fn) bad(n ast.Node, format string, args ...any) string {
	return f.c.problem(n.Pos(), format, args...)
}

// base finds the variable that a place is part of, unless the way there goes
// through a pointer, slice or map.
func (f *fn) base(e ast.Expr) types.Object {
	switch e := ast.Unparen(e).(type) {
	case *ast.Ident:
		return f.q.Info.Uses[e]
	case *ast.SelectorExpr:
		if s := f.q.Info.Selections[e]; s != nil && s.Kind() == types.FieldVal && !s.Indirect() {
			return f.base(e.X)
		}
	case *ast.IndexExpr:
		if _, ok := f.typeOf(e.X).Underlying().(*types.Array); ok {
			return f.base(e.X)
		}
	}
	return nil
}

// alone says that a variable is local and that only its own name leads to it.
func (f *fn) alone(o types.Object) bool {
	u := f.use[o]
	return u != nil && !u.addr && !u.captured
}

// analyse walks a declaration once and records how its variables are used.
func (f *fn) analyse(root ast.Node) {
	info := f.q.Info
	f.use = map[types.Object]*usage{}
	get := func(o types.Object) *usage {
		u := f.use[o]
		if u == nil {
			u = &usage{}
			f.use[o] = u
		}
		return u
	}
	local := func(o types.Object) types.Object {
		v, ok := o.(*types.Var)
		if !ok || v.IsField() || v.Pkg() != nil && v.Parent() == v.Pkg().Scope() {
			return nil
		}
		return v
	}
	root1 := func(e ast.Expr) (types.Object, bool) {
		_, whole := ast.Unparen(e).(*ast.Ident)
		return local(f.base(e)), whole
	}
	assign := func(e ast.Expr) {
		if id, ok := e.(*ast.Ident); ok && info.Defs[id] != nil {
			return
		}
		if o, whole := root1(e); o != nil {
			u := get(o)
			u.assigns++
			if !whole {
				u.fields = true
				u.inArray = u.inArray || f.inArray(e)
			}
		}
	}
	addr := func(e ast.Expr) {
		if o, _ := root1(e); o != nil {
			get(o).addr = true
		}
	}
	var inside []ast.Node // literals and loops over functions around this place
	capture := func(u *usage) {
		u.captured = true
		for i := len(inside) - 1; i >= 0 && inside[i] != u.home; i-- {
			if l, ok := inside[i].(*ast.FuncLit); ok {
				u.lits = append(u.lits, l)
			} else {
				u.inRange = true
			}
		}
	}
	var walk func(n, home ast.Node)
	walk = func(n, home ast.Node) {
		ast.Inspect(n, func(m ast.Node) bool {
			if m == nil || m == n && m != root {
				return m != nil
			}
			switch m := m.(type) {
			case *ast.FuncLit:
				inside = append(inside, m)
				walk(m, m)
				inside = inside[:len(inside)-1]
				return false
			case *ast.Ident:
				if o := info.Defs[m]; o != nil {
					if _, ok := o.(*types.Var); ok {
						get(o).home = home
					}
				} else if to, ok := info.Uses[m].(*types.PkgName); ok {
					f.c.uses[to.Imported()] = true
				} else if o := info.Uses[m]; o != nil && o.Pkg() != nil && o.Pkg() != f.q.Types && o.Parent() == o.Pkg().Scope() {
					f.c.uses[o.Pkg()] = true // through an import with a dot
				} else if o := local(info.Uses[m]); o != nil {
					if u := get(o); u.home != nil && u.home != home {
						capture(u)
					}
				}
			case *ast.TypeSwitchStmt:
				for _, cl := range m.Body.List {
					if o := info.Implicits[cl]; o != nil {
						get(o).home, get(o).clause = home, cl.(*ast.CaseClause)
					}
				}
			case *ast.AssignStmt:
				for _, l := range m.Lhs {
					assign(l)
				}
			case *ast.IncDecStmt:
				assign(m.X)
			case *ast.ForStmt:
				if a, ok := m.Init.(*ast.AssignStmt); ok && a.Tok == token.DEFINE {
					for _, l := range a.Lhs {
						if o := info.Defs[l.(*ast.Ident)]; o != nil {
							get(o).loop = true
						}
					}
				}
			case *ast.RangeStmt:
				if m.Tok == token.ASSIGN {
					for _, l := range []ast.Expr{m.Key, m.Value} {
						if l != nil {
							assign(l)
						}
					}
				}
				if t := info.TypeOf(m.X); t != nil && f.direct(m) == "" {
					if _, ok := f.c.subst(t, f.e).Underlying().(*types.Signature); ok {
						walk(&ast.ParenExpr{X: m.X}, home) // walk leaves out the node itself
						for _, l := range []ast.Expr{m.Key, m.Value} {
							if id, ok := l.(*ast.Ident); ok && info.Defs[id] != nil {
								get(info.Defs[id]).home = m
							} else if l != nil {
								// The loop body assigns to it, so it reads the parts of the place.
								if o, _ := root1(l); o != nil {
									get(o).captured, get(o).inRange = true, true
								}
								inside = append(inside, m)
								walk(l, m)
								inside = inside[:len(inside)-1]
							}
						}
						inside = append(inside, m)
						walk(m.Body, m)
						inside = inside[:len(inside)-1]
						return false
					}
				}
			case *ast.UnaryExpr:
				if m.Op == token.AND {
					addr(m.X)
				}
			case *ast.SliceExpr:
				if _, ok := f.typeOf(m.X).Underlying().(*types.Array); ok {
					addr(m.X)
				}
			case *ast.SelectorExpr:
				if s := info.Selections[m]; s != nil && s.Kind() == types.MethodVal {
					sig := s.Obj().Type().(*types.Signature)
					if _, ptr := types.Unalias(sig.Recv().Type()).(*types.Pointer); ptr {
						if _, isPtr := s.Recv().Underlying().(*types.Pointer); !isPtr {
							// The path may cross an embedded pointer first.
							t := s.Recv()
							direct := true
							for _, i := range s.Index()[:len(s.Index())-1] {
								if _, ok := t.Underlying().(*types.Pointer); ok {
									direct = false
									break
								}
								t = t.Underlying().(*types.Struct).Field(i).Type()
							}
							if _, ok := t.Underlying().(*types.Pointer); ok && len(s.Index()) > 1 {
								direct = false
							}
							if direct {
								addr(m.X)
							}
						}
					}
				}
			}
			return true
		})
	}
	walk(root, root)
	f.wholes(root, local, func(o types.Object, returned bool) {
		u := get(o)
		u.whole, u.returned = true, u.returned || returned
	})
	f.root = root
}

func (f *fn) boxes(o types.Object, r *rep) bool {
	u := f.use[o]
	if u == nil {
		return r.k == kArray
	}
	if u.captured && u.assigns > 0 || u.addr || r.k == kArray {
		return true
	}
	return u.fields && (r.k != kStruct || len(r.fields) > 8 || u.inArray || r.holdsArray() && !u.whole)
}

// inArray says whether assigning to a part of a variable changes an array.
func (f *fn) inArray(e ast.Expr) bool {
	found := f.mayHoldArray(f.typeOf(e))
	for !found {
		switch x := ast.Unparen(e).(type) {
		case *ast.IndexExpr:
			found = true
		case *ast.SelectorExpr:
			e = x.X
		default:
			return false
		}
	}
	return true
}

// copies says whether a function needs its own copy of a parameter.
func (f *fn) copies(o types.Object, r *rep) bool {
	return f.boxes(o, r) && r.k != kArray || f.mutable(o) || r.k == kArray && f.use[o] != nil
}

func (f *fn) mutable(o types.Object) bool {
	u := f.use[o]
	return u != nil && u.assigns > 0
}

// declare introduces a local variable with a first value.
func (f *fn) declare(o types.Object, v ex) *lvar {
	r := f.c.rep(f.objType(o))
	if o.Name() == "_" {
		f.discard(v)
		return nil
	}
	l := &lvar{r: r, boxed: f.boxes(o, r), mut: f.mutable(o)}
	if l.boxed && f.onStack(o, r) && !(r.k == kArray && v.fresh && !v.zero) {
		at := f.spot(max(r.size, 1))
		if !v.zero {
			// The value can read the variable that this one hides.
			v = f.spill(v, "v")
		}
		l.name = f.fresh(o.Name())
		if v.zero || r.k == kStruct || r.k == kArray {
			f.line("let %s=clear_frame(%s,%d)", l.name, at, max(r.size, 1))
		} else {
			f.line("let %s=%s", l.name, at)
		}
		if !v.zero {
			f.stmtLine(f.c.store(r, l.name, v.s))
		}
		f.vars[o] = l
		return l
	}
	if l.boxed {
		if v.zero || v.st == 0 || r.k == kArray && !v.fresh {
			l.name = f.fresh(o.Name())
			f.line("let %s=alloc(%d)", l.name, max(r.size, 1))
			if !v.zero {
				f.stmtLine(f.c.store(r, l.name, v.s))
			}
		} else if r.k == kArray {
			l.name = f.fresh(o.Name())
			f.line("let %s=%s", l.name, v.s)
		} else {
			l.name = f.fresh(o.Name())
			f.line("let %s=%s(%s)", l.name, f.c.boxer(r), v.s)
		}
		f.vars[o] = l
		return l
	}
	l.name = f.fresh(o.Name())
	f.let(l.name, v, r, l.mut)
	f.vars[o] = l
	return l
}

// boxer copies a value to a new cell.
func (c *ctx) boxer(r *rep) string {
	return c.helper("cell:"+r.sfx, "cell_"+r.sfx, func(name string) string {
		return "fn " + name + "(self:G,v:" + c.typeName(r) + ")->usize = {\n  let p=alloc(" + fmt.Sprint(max(r.size, 1)) + ")\n  " + c.store(r, "p", "v") + "\n  p\n}"
	})
}

func (f *fn) stmtLine(s string) {
	if s != "" {
		f.line("%s", s)
	}
}

// put stores a value. One without a size can still come from a call.
func (f *fn) put(r *rep, at string, v ex) {
	if r.k == kEmpty {
		f.discard(v)
		return
	}
	f.stmtLine(f.c.store(r, at, v.s))
}

func (f *fn) let(name string, v ex, r *rep, mut bool) {
	m := ""
	if mut {
		m = "mut "
	}
	t := ""
	if v.lit && r.name != "usize" {
		t = ":" + f.c.typeName(r)
	}
	f.line("let %s%s%s=%s", m, name, t, v.s)
}

func (f *fn) discard(v ex) {
	if v.st == 2 {
		f.let(f.fresh("unused"), v, v.r, false)
	}
}

// drop is discard for a value that a program reads or writes without using
// it. An index in there can still be out of range.
func (f *fn) drop(v ex) {
	if v.st == 1 && !isName(v.s) || strings.Contains(v.s, "cell(") {
		v.st = 2
	}
	f.discard(v)
}

func (f *fn) spill(v ex, want string) ex {
	if v.st == 0 {
		return v
	}
	n := f.fresh(want)
	f.let(n, v, v.r, false)
	return ex{s: n, p: pAtom, r: v.r}
}

// function translates one declaration.
func (c *ctx) function(name string, o *types.Func, d *ast.FuncDecl, q *pkg, e env) {
	c.current = name
	defer func() {
		if r := recover(); r != nil {
			c.giveUp(o.Pos(), r)
			c.funcs = append(c.funcs, c.stub(name, o, e, "untranslated "+o.FullName()))
		}
	}()
	n := 0
	f := &fn{c: c, q: q, e: e, name: name, vars: map[types.Object]*lvar{}, nlit: &n}
	f.sig = o.Type().(*types.Signature)
	if d.Body == nil {
		if t := directive(d); t != "" {
			c.funcs = append(c.funcs, c.primitive(name, o, f, t))
			return
		}
		c.problem(o.Pos(), "no body for %s", o.FullName())
		c.funcs = append(c.funcs, c.stub(name, o, e, "missing "+o.FullName()))
		return
	}
	i := len(c.funcs)
	c.funcs = append(c.funcs, "")
	f.analyse(d)
	var params []types.Object
	if d.Recv != nil && len(d.Recv.List[0].Names) > 0 {
		params = append(params, q.Info.Defs[d.Recv.List[0].Names[0]])
	} else if d.Recv != nil {
		params = append(params, nil)
	}
	for j := 0; j < f.sig.Params().Len(); j++ {
		params = append(params, f.sig.Params().At(j))
	}
	rt := f.sig.Recv()
	head := f.header(params, func(j int) types.Type {
		if rt != nil {
			if j == 0 {
				return rt.Type()
			}
			j--
		}
		return f.sig.Params().At(j).Type()
	}, "")
	f.body(d.Body, f.sig.Results())
	c.funcs[i] = f.finish(head)
}

// directive finds `//slop: BODY` above a function without a body.
func directive(d *ast.FuncDecl) string {
	if d.Doc == nil {
		return ""
	}
	var out []string
	for _, l := range d.Doc.List {
		if s, ok := strings.CutPrefix(l.Text, "//slop:"); ok {
			out = append(out, s)
		}
	}
	return strings.TrimSpace(strings.Join(out, "\n"))
}

// primitive writes a function whose body is Slop. In it, @name stands for the
// Slop function translated from name in the same package.
func (c *ctx) primitive(name string, o *types.Func, f *fn, body string) string {
	body = regexp.MustCompile(`@\w+`).ReplaceAllStringFunc(body, func(s string) string {
		return c.fnRef(o.Pkg().Scope().Lookup(s[1:]).(*types.Func), nil)
	})
	var ps []string
	if r := f.sig.Recv(); r != nil {
		ps = append(ps, r.Name()+":"+c.typeName(c.rep(c.subst(r.Type(), f.e))))
	}
	for i := 0; i < f.sig.Params().Len(); i++ {
		p := f.sig.Params().At(i)
		ps = append(ps, p.Name()+":"+c.typeName(c.rep(f.objType(p))))
	}
	return "fn " + name + "(" + strings.Join(append([]string{"self:G"}, ps...), ",") + ")->" + c.typeName(c.tupleRep(c.substTuple(f.sig.Results(), f.e))) + " = " + body
}

// header writes the signature, and copies parameters that the body changes.
func (f *fn) header(params []types.Object, typ func(int) types.Type, envParam string) string {
	f.scopes = []map[string]bool{{"self": true, "frame": true}}
	f.ind = 1
	var b strings.Builder
	b.WriteString("fn " + f.name + "(self:G" + envParam)
	type copyVar struct {
		o    types.Object
		from string
		r    *rep
	}
	var copies []copyVar
	for i, p := range params {
		r := f.c.rep(f.c.subst(typ(i), f.e))
		want, named := "unused", p != nil && p.Name() != "_" && p.Name() != ""
		if named {
			want = p.Name()
		}
		var n string
		if named && f.copies(p, r) {
			n = f.fresh(want + "_in")
			copies = append(copies, copyVar{p, n, r})
		} else {
			n = f.fresh(want)
			if p != nil {
				f.vars[p] = &lvar{name: n, r: r, boxed: r.k == kArray}
			}
		}
		b.WriteString("," + n + ":" + f.c.typeName(r))
	}
	for _, v := range copies {
		f.declare(v.o, ex{s: v.from, p: pAtom, r: v.r, st: 1})
	}
	return b.String()
}

func (f *fn) body(b *ast.BlockStmt, results *types.Tuple) {
	f.res = f.c.tupleRep(f.c.substTuple(results, f.e))
	head := len(f.out)
	if results.Len() > 0 && results.At(0).Name() != "" {
		for i := 0; i < results.Len(); i++ {
			v := results.At(i)
			f.named = append(f.named, v)
			if v.Name() == "_" {
				r := f.c.rep(f.objType(v))
				f.vars[v] = &lvar{name: f.fresh("result"), r: r}
				f.let(f.vars[v].name, ex{s: f.c.zero(r), lit: r.k == kInt}, r, hasDefer(b))
				continue
			}
			if f.use[v] == nil {
				f.use[v] = &usage{}
			}
			f.use[v].whole, f.use[v].returned = true, true
			if hasDefer(b) || f.outlives(v) {
				// Every return with values sets it.
				f.use[v].assigns++
			}
			f.declare(v, f.zeroEx(f.objType(v)))
		}
	}
	if hasDefer(b) {
		f.defers = f.fresh("defers")
		if f.c.escapes != nil {
			f.line("let %s=clear_frame(%s,1)", f.defers, f.spot(1))
		} else {
			f.line("let %s=alloc(1)", f.defers)
		}
	}
	done := f.stmts(b.List)
	if !done && f.res.k == kUnit {
		f.runDefers()
	}
	if f.res.k == kUnit {
		if len(f.out) == 0 || strings.HasPrefix(strings.TrimSpace(f.out[len(f.out)-1]), "let ") {
			f.line("()")
		}
	} else if last := f.out[len(f.out)-1]; !strings.HasPrefix(last, "  return ") {
		f.line("%s", f.c.zero(f.res))
	}
	// The header knows the result type only now.
	f.out = append([]string{")->" + f.c.typeName(f.res) + " = {"}, f.out...)
	_ = head
}

func hasDefer(b *ast.BlockStmt) bool {
	found := false
	ast.Inspect(b, func(n ast.Node) bool {
		switch n.(type) {
		case *ast.FuncLit:
			return false
		case *ast.DeferStmt:
			found = true
		}
		return !found
	})
	return found
}

func (f *fn) runDefers() {
	if f.defers != "" {
		f.c.dispatcher(nil, repUnit)
		if f.c.throwing != nil {
			f.line("run_catching(%s)", f.defers)
		} else {
			f.line("run_defers(%s)", f.defers)
		}
	}
}

// child starts a function nested in this one.
func (f *fn) child() *fn {
	*f.nlit++
	base := f.name
	return &fn{c: f.c, q: f.q, e: f.e, name: f.c.uniq(fmt.Sprintf("lit:%s:%d", base, *f.nlit), fmt.Sprintf("%s_fn%d", base, *f.nlit)),
		vars: map[types.Object]*lvar{}, use: f.use, nlit: f.nlit}
}

// free lists the enclosing function's variables that a nested body reads.
func (f *fn) free(nodes ...ast.Node) []types.Object {
	seen := map[types.Object]bool{}
	var out []types.Object
	for _, n := range nodes {
		if n == nil {
			continue
		}
		ast.Inspect(n, func(m ast.Node) bool {
			if id, ok := m.(*ast.Ident); ok {
				if o := f.q.Info.Uses[id]; o != nil && f.vars[o] != nil && !seen[o] {
					seen[o] = true
					out = append(out, o)
				}
			}
			return true
		})
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Pos() < out[j].Pos() })
	return out
}

// capture passes variables through a closure's record. It returns the
// arguments for the record and binds the same variables inside.
func (f *fn) capture(in *fn, free []types.Object) (args []string, reps []*rep, names []string) {
	in.scopes = []map[string]bool{{"self": true, "env": true, "frame": true}}
	in.ind = 1
	for _, o := range free {
		l := f.vars[o]
		r := l.r
		if l.boxed {
			r = repPtr
		}
		args = append(args, l.name)
		reps = append(reps, r)
		n := in.fresh(o.Name())
		names = append(names, n)
		in.vars[o] = &lvar{name: n, r: l.r, boxed: l.boxed}
	}
	return
}

func (c *ctx) closureMaker(id int, name string, reps []*rep) string {
	return c.helper(fmt.Sprintf("closure:%d", id), "new_"+name, func(n string) string {
		var ps, st []string
		off := 1
		for i, r := range reps {
			ps = append(ps, fmt.Sprintf(",c%d:%s", i, c.typeName(r)))
			if s := c.store(r, plus("p", off), fmt.Sprintf("c%d", i)); s != "" {
				st = append(st, "  "+s+"\n")
			}
			off += r.size
		}
		return "fn " + n + "(self:G" + strings.Join(ps, "") + ")->usize = {\n  let p=alloc(" + fmt.Sprint(off) + ")\n  put_ptr(p," + fmt.Sprint(id) + ")\n" + strings.Join(st, "") + "  p\n}"
	})
}

// closureAt is a maker that fills a place in the caller's frame.
func (c *ctx) closureAt(maker string, reps []*rep) string {
	return c.helper("at:"+maker, maker+"_at", func(n string) string {
		var ps, st strings.Builder
		off := 1
		for i, r := range reps {
			fmt.Fprintf(&ps, ",c%d:%s", i, c.typeName(r))
			if s := c.store(r, plus("p", off), fmt.Sprintf("c%d", i)); s != "" {
				st.WriteString("  " + s + "\n")
			}
			off += r.size
		}
		return "fn " + n + "(self:G,p:usize" + ps.String() + ")->usize = {\n  put_ptr(p," + fmt.Sprint(c.makerID[maker]) + ")\n" + st.String() + "  p\n}"
	})
}

func (f *fn) loadCaptures(in *fn, free []types.Object, reps []*rep, names []string) {
	off := 1
	for i := range free {
		load := f.c.load
		if u := f.use[free[i]]; u != nil && !u.whole {
			load = f.c.peek // Nothing changes its arrays, and none of them leaves.
		}
		in.line("let %s=%s", names[i], load(reps[i], plus("env", off)))
		off += reps[i].size
	}
}

func (f *fn) closure(e *ast.FuncLit) ex {
	in := f.child()
	in.root = e
	sig := f.q.Info.TypeOf(e).(*types.Signature)
	in.sig = sig
	free := f.free(e)
	args, reps, names := f.capture(in, free)
	var params []types.Object
	for i := 0; i < sig.Params().Len(); i++ {
		params = append(params, sig.Params().At(i))
	}
	i := len(f.c.funcs)
	f.c.funcs = append(f.c.funcs, "")
	scopes := in.scopes
	head := in.header2(params, func(i int) types.Type { return sig.Params().At(i).Type() }, scopes, func() { f.loadCaptures(in, free, reps, names) })
	in.body(e.Body, sig.Results())
	f.c.funcs[i] = in.finish(head)
	ps, res := f.c.sigReps(f.c.subst(sig, f.e).(*types.Signature))
	v := f.closureValue(in.name, args, reps, ps, res)
	if f.inFrame(e.Pos()) {
		v.s = f.framedClosure(v.s, reps)
	}
	return v
}

// framedClosure turns the call that makes a closure into one that puts it in
// the frame.
func (f *fn) framedClosure(call string, reps []*rep) string {
	size := 1
	for _, r := range reps {
		size += r.size
	}
	maker, rest, _ := strings.Cut(call, "(")
	if rest != ")" {
		rest = "," + rest
	}
	return f.c.closureAt(maker, reps) + "(" + f.spot(size) + rest
}

func (f *fn) header2(params []types.Object, typ func(int) types.Type, scopes []map[string]bool, load func()) string {
	// Names of captures must not clash with parameters, so load them first.
	f.scopes = scopes
	f.ind = 1
	load()
	var b strings.Builder
	b.WriteString("fn " + f.name + "(self:G,env:usize")
	for i, p := range params {
		r := f.c.rep(f.c.subst(typ(i), f.e))
		want, named := "unused", p != nil && p.Name() != "_" && p.Name() != ""
		if named {
			want = p.Name()
		}
		if named && f.copies(p, r) {
			n := f.fresh(want + "_in")
			b.WriteString("," + n + ":" + f.c.typeName(r))
			f.declare(p, ex{s: n, p: pAtom, r: r, st: 1})
		} else {
			n := f.fresh(want)
			b.WriteString("," + n + ":" + f.c.typeName(r))
			if p != nil {
				f.vars[p] = &lvar{name: n, r: r, boxed: r.k == kArray}
			}
		}
	}
	return b.String()
}

func (f *fn) closureValue(name string, args []string, reps, params []*rep, res *rep) ex {
	call := name + "(f"
	for i := range params {
		call += fmt.Sprintf(",a%d", i)
	}
	id := f.c.addClosure(params, res, call+")")
	maker := f.c.closureMaker(id, name, reps)
	f.c.makerID[maker] = id
	return ex{s: maker + "(" + strings.Join(args, ",") + ")", p: pAtom, r: repPtr, st: 2}
}

func (c *ctx) initializer(in *types.Initializer, q *pkg) {
	n := 0
	f := &fn{c: c, q: q, vars: map[types.Object]*lvar{}, nlit: &n}
	f.name = c.uniq(fmt.Sprintf("init:%s:%d", q.Path, in.Rhs.Pos()), "init_"+in.Lhs[0].Name())
	c.from[f.name] = c.globalFrom[in]
	c.current = f.name
	c.initNames[in] = f.name
	defer func() {
		if r := recover(); r != nil {
			c.giveUp(in.Rhs.Pos(), r)
			c.funcs = append(c.funcs, "fn "+f.name+"(self:G)->Unit = "+c.gap("untranslated "+in.Lhs[0].Name()))
		}
	}()
	f.analyse(&ast.ExprStmt{X: in.Rhs})
	f.root = nil // no wrapper, so no frame
	f.scopes = []map[string]bool{{"self": true, "frame": true}}
	f.ind = 1
	if in.Lhs[0].Name() == "_" && len(in.Lhs) == 1 {
		f.discard(f.expr(in.Rhs))
	} else if len(in.Lhs) == 1 {
		v := in.Lhs[0]
		r := c.rep(v.Type())
		f.storeNew(in.Rhs, v.Type(), ex{s: c.global(v), p: pAtom, r: repPtr}, r)
	} else {
		t, ts := f.spill(f.tuple(in.Rhs), "r"), f.tupleTypes(in.Rhs)
		for i, v := range in.Lhs {
			if v.Name() != "_" {
				x := atom(t.s+"."+string(rune('a'+i)), 0, c.rep(ts[i]))
				f.put(c.rep(v.Type()), c.global(v), f.convert(x, ts[i], v.Type()))
			}
		}
	}
	if len(f.out) == 0 {
		f.line("()")
	}
	c.funcs = append(c.funcs, "fn "+f.name+"(self:G)->Unit = {\n"+strings.Join(f.out, "\n")+"\n}")
}

func (f *fn) storeNew(e ast.Expr, t types.Type, at ex, r *rep) {
	v := f.to(e, t)
	if !v.zero || v.st > 0 {
		f.put(r, at.s, v)
	}
}
