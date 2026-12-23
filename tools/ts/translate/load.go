// Command translate turns a Go program into Slop. It reads the program's
// packages and the parts of the standard library they reach, checks their
// types, and writes only the functions that `main` can call.
package main

import (
	"bytes"
	"encoding/json"
	"go/ast"
	"go/parser"
	"go/token"
	"go/types"
	"go/version"
	"io"
	"os"
	"os/exec"
	"path/filepath"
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
	Module    bool // not from Go's own library
	Old       bool // from before Go 1.22, when loops shared their variables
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
}

type listed struct {
	ImportPath string
	Dir        string
	GoFiles    []string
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
			if d.Name.Name == "init" {
				return nil
			}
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
	args := append([]string{"list", "-deps", "-tags=math_big_pure_go,purego", "-json=ImportPath,Dir,GoFiles,ImportMap,Module"}, patterns...)
	cmd := exec.Command("go", args...)
	cmd.Dir = dir
	cmd.Env = append(os.Environ(), "CGO_ENABLED=0", "GOARCH=mips64le")
	cmd.Stderr = os.Stderr
	out, err := cmd.Output()
	if err != nil {
		return nil, err
	}
	p := &program{fset: token.NewFileSet(), pkgs: map[string]*pkg{},
		decls: map[*types.Func]*ast.FuncDecl{}, home: map[*types.Func]*pkg{}, added: map[*types.Func]bool{}, setup: map[string][]*types.Func{}}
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
		order = append([]listed{{ImportPath: "slop", Dir: extra}}, order...)
	}
	for i, l := range order {
		if l.ImportPath == "unsafe" || i > 0 && l.ImportPath == "slop" {
			continue
		}
		q := &pkg{Path: l.ImportPath, Dir: l.Dir, ImportMap: l.ImportMap}
		if q.Module = l.Module != nil; q.Module {
			q.Old = version.Compare("go"+l.Module.GoVersion, "go1.22") < 0
		}
		over, replace := overlayFiles(overlay, l.ImportPath)
		gone, goneTypes := map[string]bool{}, map[string]bool{}
		var added []*ast.File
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
				if len(over) > 0 {
					dropDecls(f, gone, goneTypes)
				}
				q.Files = append(q.Files, f)
			}
		}
		q.Files = append(q.Files, added...)
		q.Added = len(added)
		p.check(q)
		p.pkgs[q.Path] = q
		p.all = append(p.all, q)
	}
	return p, nil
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
		for _, d := range f.Decls {
			if fd, ok := d.(*ast.FuncDecl); ok {
				if obj, ok := q.Info.Defs[fd.Name].(*types.Func); ok {
					p.decls[obj] = fd
					if fd.Name.Name == "init" && fd.Recv == nil {
						p.setup[q.Path] = append(p.setup[q.Path], obj)
					}
					p.home[obj] = q
					p.added[obj] = i >= len(q.Files)-q.Added
				}
			}
		}
	}
}
