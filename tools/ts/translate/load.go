// Command translate turns a Go program into Slop. It reads the program's
// packages and the parts of the standard library they reach, checks their
// types, and writes only the functions that `main` can call.
package main

import (
	"bytes"
	"encoding/json"
	"go/ast"
	"go/constant"
	"go/parser"
	"go/token"
	"go/types"
	"go/version"
	"io"
	"os"
	"os/exec"
	"path"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
)

type pkg struct {
	Path      string
	Dir       string
	Files     []*ast.File
	Added     int // files at the end that come from the overlay
	Types     *types.Package
	Info      *types.Info
	ImportMap map[string]string
	Imports   []string // also those of files that the overlay replaces
	Module    bool     // not from Go's own library
}

type program struct {
	fset *token.FileSet
	pkgs map[string]*pkg
	all  []*pkg // dependencies first
	// Bodies by origin object, filled after type checking.
	decls map[*types.Func]*ast.FuncDecl
	home  map[*types.Func]*pkg
	// Functions that the overlay supplies.
	added map[*types.Func]bool
	// The init functions of each package, in order.
	setup map[string][]*types.Func
	blank map[*types.Package]bool // imported as _ outside Go's own library
	old   map[*token.File]bool    // written for a version before Go 1.22
}

type listed struct {
	ImportPath string
	Dir        string
	GoFiles    []string
	EmbedFiles []string
	Imports    []string
	ImportMap  map[string]string
	Module     *struct{ GoVersion string }
}

// An overlay directory holds Go files for a package. Each declaration in
// them replaces the one of the same name, and new ones are added. A file named
// `replace` drops the original package altogether.
func overlayFiles(overlay, path string) (files []string, replace bool) {
	entries, err := os.ReadDir(filepath.Join(overlay, path))
	if err != nil {
		return nil, false
	}
	for _, e := range entries {
		if e.Name() == "replace" {
			replace = true
		} else if strings.HasSuffix(e.Name(), ".go") {
			files = append(files, filepath.Join(overlay, path, e.Name()))
		}
	}
	return files, replace
}

func declNames(d ast.Decl) []string {
	switch d := d.(type) {
	case *ast.FuncDecl:
		if d.Recv == nil {
			return []string{d.Name.Name}
		}
		t := d.Recv.List[0].Type
		for {
			switch x := t.(type) {
			case *ast.StarExpr:
				t = x.X
				continue
			case *ast.IndexExpr:
				t = x.X
				continue
			case *ast.IndexListExpr:
				t = x.X
				continue
			case *ast.ParenExpr:
				t = x.X
				continue
			}
			break
		}
		return []string{t.(*ast.Ident).Name + "." + d.Name.Name}
	case *ast.GenDecl:
		var out []string
		for _, s := range d.Specs {
			switch s := s.(type) {
			case *ast.TypeSpec:
				out = append(out, s.Name.Name)
			case *ast.ValueSpec:
				for _, n := range s.Names {
					out = append(out, n.Name)
				}
			}
		}
		return out
	}
	return nil
}

func dropDecls(f *ast.File, gone map[string]bool, types map[string]bool) {
	var keep []ast.Decl
	for _, d := range f.Decls {
		names := declNames(d)
		if fd, ok := d.(*ast.FuncDecl); ok {
			if len(names) == 1 && (gone[names[0]] || fd.Recv != nil && types[strings.Split(names[0], ".")[0]]) {
				continue
			}
		} else if gd, ok := d.(*ast.GenDecl); ok && gd.Tok != token.IMPORT {
			var specs []ast.Spec
			for _, s := range gd.Specs {
				one := &ast.GenDecl{Tok: gd.Tok, Specs: []ast.Spec{s}}
				ns := declNames(one)
				all := len(ns) > 0
				for _, n := range ns {
					all = all && gone[n]
				}
				if !all {
					specs = append(specs, s)
				}
			}
			if len(specs) == 0 {
				continue
			}
			gd.Specs = specs
		}
		keep = append(keep, d)
	}
	f.Decls = keep
}

func load(dir, overlay string, patterns ...string) (*program, error) {
	args := append([]string{"list", "-deps", "-tags=math_big_pure_go,purego", "-json=ImportPath,Dir,GoFiles,EmbedFiles,Imports,ImportMap,Module"}, patterns...)
	cmd := exec.Command("go", args...)
	cmd.Dir = dir
	cmd.Env = append(os.Environ(), "CGO_ENABLED=0", "GOARCH=mips64le")
	cmd.Stderr = os.Stderr
	out, err := cmd.Output()
	if err != nil {
		return nil, err
	}
	p := &program{fset: token.NewFileSet(), pkgs: map[string]*pkg{},
		decls: map[*types.Func]*ast.FuncDecl{}, home: map[*types.Func]*pkg{}, added: map[*types.Func]bool{}, setup: map[string][]*types.Func{}, blank: map[*types.Package]bool{}, old: map[*token.File]bool{}}
	var order []listed
	dec := json.NewDecoder(bytes.NewReader(out))
	for {
		var l listed
		if err := dec.Decode(&l); err == io.EOF {
			break
		} else if err != nil {
			return nil, err
		}
		order = append(order, l)
	}
	// Files that only the overlay uses go first.
	extra := filepath.Join(overlay, "slop")
	if _, err := os.Stat(extra); err == nil {
		order = append([]listed{{ImportPath: helpers, Dir: extra}}, order...)
	}
	for _, l := range order {
		if l.ImportPath == "unsafe" {
			continue
		}
		q := &pkg{Path: l.ImportPath, Dir: l.Dir, Imports: l.Imports, ImportMap: l.ImportMap, Module: l.Module != nil}
		over, replace := overlayFiles(overlay, l.ImportPath)
		if l.ImportPath == "slop" {
			over = nil // the program's own
		}
		gone, goneTypes := map[string]bool{}, map[string]bool{}
		var added []*ast.File
		var files []embed
		for _, name := range over {
			f, err := parser.ParseFile(p.fset, name, nil, parser.ParseComments|parser.SkipObjectResolution)
			if err != nil {
				return nil, err
			}
			for _, d := range f.Decls {
				for _, n := range declNames(d) {
					gone[n] = true
					if gd, ok := d.(*ast.GenDecl); ok && gd.Tok == token.TYPE {
						goneTypes[n] = true
					}
				}
			}
			added = append(added, f)
		}
		if !replace {
			for _, name := range l.GoFiles {
				f, err := parser.ParseFile(p.fset, filepath.Join(l.Dir, name), nil, parser.ParseComments|parser.SkipObjectResolution)
				if err != nil {
					return nil, err
				}
				files = append(files, embeds(f, l.EmbedFiles)...)
				if len(over) > 0 {
					dropDecls(f, gone, goneTypes)
				}
				q.Files = append(q.Files, f)
			}
		}
		q.Files = append(q.Files, added...)
		q.Added = len(added)
		for _, f := range q.Files {
			// A build tag such as go1.21 sets the version of its file.
			needs := f.GoVersion
			if needs == "" && q.Module {
				needs = "go" + l.Module.GoVersion
			}
			p.old[p.fset.File(f.Package)] = needs != "" && version.Compare(needs, "go1.22") < 0
		}
		p.check(q)
		for _, e := range files {
			if err := q.fill(e); err != nil {
				return nil, err
			}
		}
		for _, i := range q.Types.Imports() {
			q.Imports = append(q.Imports, i.Path())
		}
		p.pkgs[q.Path] = q
		p.all = append(p.all, q)
	}
	return p, nil
}

// helpers is the package that overlay files import as slop. A program can have
// a package slop of its own, but no path of a package starts with a dot.
const helpers = "./slop"

// An embed is a variable below a //go:embed comment and the first file that the
// comment asks for. Text and bytes come from one file.
type embed struct {
	v    *ast.ValueSpec
	file string
}

func embeds(f *ast.File, files []string) (out []embed) {
	var vars []*ast.ValueSpec
	for _, d := range f.Decls {
		if gd, ok := d.(*ast.GenDecl); ok && gd.Tok == token.VAR {
			for _, s := range gd.Specs {
				vars = append(vars, s.(*ast.ValueSpec))
			}
		}
	}
	for _, group := range f.Comments {
		for _, c := range group.List {
			list, ok := strings.CutPrefix(c.Text, "//go:embed")
			i := slices.IndexFunc(vars, func(s *ast.ValueSpec) bool { return s.Pos() > c.Pos() })
			if !ok || i < 0 || len(out) > 0 && out[len(out)-1].v == vars[i] {
				continue
			}
			pattern := append(strings.Fields(list), "")[0]
			if quoted, err := strconv.QuotedPrefix(strings.TrimSpace(list)); err == nil {
				pattern, _ = strconv.Unquote(quoted)
			}
			j := slices.IndexFunc(files, func(file string) bool {
				for ; file != "."; file = path.Dir(file) {
					if ok, _ := path.Match(strings.TrimPrefix(pattern, "all:"), file); ok {
						return true
					}
				}
				return false
			})
			if j >= 0 {
				out = append(out, embed{vars[i], files[j]})
			}
		}
	}
	return out
}

// fill gives a variable the text of its file as a first value.
func (q *pkg) fill(from embed) error {
	v, ok := q.Info.Defs[from.v.Names[0]].(*types.Var)
	if !ok {
		return nil // The overlay replaces it.
	}
	text, err := os.ReadFile(filepath.Join(q.Dir, from.file))
	if err != nil {
		return err
	}
	var e ast.Expr = &ast.BasicLit{ValuePos: from.v.Pos(), Kind: token.STRING}
	q.Info.Types[e] = types.TypeAndValue{Type: v.Type(), Value: constant.MakeString(string(text))}
	if _, ok := v.Type().Underlying().(*types.Slice); ok {
		q.Info.Types[e] = types.TypeAndValue{Type: types.Typ[types.String], Value: constant.MakeString(string(text))}
		e = &ast.CallExpr{Fun: from.v.Type, Args: []ast.Expr{e}}
		q.Info.Types[e] = types.TypeAndValue{Type: v.Type()}
	} else if !isText(v.Type()) {
		// Using it is a problem.
		e = &ast.Ident{NamePos: from.v.Pos(), Name: v.Name() + " of type " + v.Type().String()}
		q.Info.Types[e] = types.TypeAndValue{Type: v.Type()}
	}
	q.Info.InitOrder = append(q.Info.InitOrder, &types.Initializer{Lhs: []*types.Var{v}, Rhs: e})
	return nil
}

type importer struct {
	p *program
	q *pkg
}

func (im importer) Import(path string) (*types.Package, error) {
	if path == "unsafe" {
		return types.Unsafe, nil
	}
	if m, ok := im.q.ImportMap[path]; ok {
		path = m
	} else if path == "slop" && im.q.Added > 0 {
		path = helpers
	}
	if q := im.p.pkgs[path]; q != nil {
		return q.Types, nil
	}
	return nil, &os.PathError{Op: "import", Path: path, Err: os.ErrNotExist}
}

var showTypeErrors = os.Getenv("TYPE_ERRORS") != ""

func (p *program) check(q *pkg) {
	q.Info = &types.Info{
		Types:      map[ast.Expr]types.TypeAndValue{},
		Instances:  map[*ast.Ident]types.Instance{},
		Defs:       map[*ast.Ident]types.Object{},
		Uses:       map[*ast.Ident]types.Object{},
		Implicits:  map[ast.Node]types.Object{},
		Selections: map[*ast.SelectorExpr]*types.Selection{},
	}
	conf := types.Config{Importer: importer{p, q}, Sizes: types.SizesFor("gc", "amd64"), Error: func(err error) {
		if showTypeErrors && !strings.Contains(err.Error(), "imported and not used") && !strings.Contains(err.Error(), "missing function body") {
			println(q.Path, err.Error())
		}
	}}
	q.Types, _ = conf.Check(q.Path, p.fset, q.Files, q.Info)
	for _, f := range q.Files {
		lowerGotos(f)
	}
	for i, f := range q.Files {
		for _, s := range f.Imports {
			if n, ok := q.Info.Defs[s.Name].(*types.PkgName); ok && n.Name() == "_" && q.Module {
				p.blank[n.Imported()] = true
			}
		}
		for _, d := range f.Decls {
			if fd, ok := d.(*ast.FuncDecl); ok {
				if obj, ok := q.Info.Defs[fd.Name].(*types.Func); ok {
					p.decls[obj] = fd
					if fd.Name.Name == "init" && fd.Recv == nil && len(fd.Body.List) > 0 {
						p.setup[q.Path] = append(p.setup[q.Path], obj)
					}
					p.home[obj] = q
					p.added[obj] = i >= len(q.Files)-q.Added
				}
			}
		}
	}
}

// startOrder says how Go starts a program. Plain data is in place before
// anything runs. The variables in late get their values while it runs, when
// their package has its turn. That's always the first package by name among
// those whose imports are ready, and one with nothing to run is always ready.
func (p *program) startOrder() (order []*pkg, late map[types.Object]bool) {
	late = map[types.Object]bool{}
	runs := map[string]bool{}
	waits := func(q *pkg) bool {
		return slices.ContainsFunc(q.Imports, func(path string) bool { return runs[path] })
	}
	var left []*pkg
	for _, q := range p.all {
		// Go's own versions of these have something to run.
		work := q.Path == "runtime" || q.Path == "internal/bytealg" || q.Path == "math" || len(p.setup[q.Path]) > 0 || waits(q)
		known, called := map[types.Object]bool{}, false
		for _, in := range q.Info.InitOrder {
			plain := p.plain(value{q: q, e: in.Rhs}, known)
			if !plain && q.calls(in.Rhs) {
				clear(known) // It could change them all.
				called = true
			} else if in.Lhs[0].Name() == "_" {
				continue
			}
			work = work || !plain
			for _, v := range in.Lhs {
				late[v] = !plain
				// The linker can set a string, and Go copies an interface while the program runs.
				known[v] = plain && !called && !isText(v.Type()) && !types.IsInterface(v.Type())
			}
		}
		if work {
			runs[q.Path] = true
			left = append(left, q)
		}
	}
	// The name is a symbol in the program that Go links.
	name := func(q *pkg) string {
		dir, last := path.Split(q.Path)
		return dir + strings.ReplaceAll(last, ".", "%2e") + "."
	}
	slices.SortFunc(left, func(a, b *pkg) int { return strings.Compare(name(a), name(b)) })
	for len(left) > 0 {
		i := slices.IndexFunc(left, func(q *pkg) bool { return !waits(q) })
		order = append(order, left[i])
		runs[left[i].Path] = false
		left = slices.Delete(left, i, i+1)
	}
	return order, late
}

// A value is an expression. If it's what a function returns, args holds what the
// parameters stand for, and depth counts the calls that lead there.
type value struct {
	q     *pkg
	e     ast.Expr
	args  map[types.Object]value
	depth int
}

// plain says that Go works out a package variable's first value when it builds
// the program. That goes for constants, functions, addresses, what is made of
// them, copies of variables with a known value and calls such as errors.New("x")
// that only return something plain. Go has more rules and also counts how much
// a function does.
func (p *program) plain(v value, known map[types.Object]bool) bool {
	q, e := v.q, ast.Unparen(v.e)
	if tv := q.Info.Types[e]; tv.Value != nil || tv.IsNil() {
		return true
	}
	at := func(x ast.Expr) bool { return p.plain(value{q, x, v.args, v.depth}, known) }
	switch e := e.(type) {
	case *ast.FuncLit:
		return v.args == nil // It could capture a parameter.
	case *ast.Ident:
		if x, ok := v.args[q.Info.Uses[e]]; ok {
			return p.plain(x, known)
		}
		_, isFunc := q.Info.Uses[e].(*types.Func)
		return isFunc || known[q.Info.Uses[e]]
	case *ast.SelectorExpr:
		_, isFunc := q.Info.Uses[e.Sel].(*types.Func)
		s := q.Info.Selections[e]
		return isFunc && (s == nil || s.Kind() == types.MethodExpr)
	case *ast.UnaryExpr:
		if lit, ok := ast.Unparen(e.X).(*ast.CompositeLit); ok {
			return at(lit)
		}
		return e.Op == token.AND && q.global(e.X)
	case *ast.CompositeLit:
		t := q.Info.TypeOf(e).Underlying()
		if to, ok := t.(*types.Pointer); ok {
			t = to.Elem().Underlying()
		}
		if _, ok := t.(*types.Map); ok {
			return false
		}
		return !slices.ContainsFunc(e.Elts, func(x ast.Expr) bool {
			if kv, ok := x.(*ast.KeyValueExpr); ok {
				x = kv.Value
			}
			return !at(x)
		})
	case *ast.CallExpr:
		if to := q.Info.Types[e.Fun]; to.IsType() {
			from := q.Info.Types[e.Args[0]]
			same := types.IsInterface(to.Type) || types.Identical(to.Type.Underlying(), from.Type.Underlying())
			return from.Value != nil || from.IsNil() || same && at(e.Args[0])
		}
		o := called(q.Info, e)
		if o == nil || v.depth > 9 {
			return false
		}
		o = o.Origin()
		if d := p.decls[o]; d != nil && d.Body != nil && len(d.Body.List) == 1 && d.Recv == nil && !o.Signature().Variadic() {
			args := map[types.Object]value{}
			for i, x := range e.Args {
				args[o.Signature().Params().At(i)] = value{q, x, v.args, v.depth}
			}
			if s, ok := d.Body.List[0].(*ast.ReturnStmt); ok && len(s.Results) == 1 {
				return p.plain(value{p.home[o], s.Results[0], args, v.depth + 1}, known)
			}
		}
	}
	return false
}

// global says whether an expression names a package variable or a fixed place
// in one.
func (q *pkg) global(e ast.Expr) bool {
	switch e := ast.Unparen(e).(type) {
	case *ast.Ident:
		o := q.Info.Uses[e]
		return o.Parent() == o.Pkg().Scope()
	case *ast.SelectorExpr:
		s := q.Info.Selections[e]
		return s == nil || !s.Indirect() && q.global(e.X)
	case *ast.IndexExpr:
		_, isArray := q.Info.TypeOf(e.X).Underlying().(*types.Array)
		return isArray && q.Info.Types[e.Index].Value != nil && q.global(e.X)
	}
	return false
}

func isText(t types.Type) bool {
	b, ok := t.Underlying().(*types.Basic)
	return ok && b.Info()&types.IsString != 0
}
