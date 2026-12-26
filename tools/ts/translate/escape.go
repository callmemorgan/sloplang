package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"fmt"
	"go/ast"
	"go/token"
	"go/types"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
)

// Go's compiler knows which variables can outlive their function, and it says
// so when asked. The rest can share a stack here too, which matters because
// the translated heap never frees anything.
type escapes struct {
	files map[string]bool // files that the compiler reported on
	moved map[string]bool // lines and names of variables that need the heap
	local map[string]bool // places of literals, method values and argument lists that do not
}

func findEscapes(p *program, dir string, patterns ...string) (*escapes, error) {
	dir, err := filepath.Abs(dir)
	if err != nil {
		return nil, err
	}
	temp, err := os.MkdirTemp("", "slop")
	if err != nil {
		return nil, err
	}
	defer os.RemoveAll(temp)
	plain, err := plainLoops(p, temp)
	if err != nil {
		return nil, err
	}
	args := append([]string{"build", "-overlay", plain, "-o", os.DevNull, "-tags=math_big_pure_go,purego", "-gcflags=all=-m -l"}, patterns...)
	cmd := exec.Command("go", args...)
	cmd.Dir = dir
	cmd.Env = append(os.Environ(), "CGO_ENABLED=0", "GOOS=linux", "GOARCH=mips64le")
	out, err := cmd.CombinedOutput()
	if err != nil {
		return nil, fmt.Errorf("go build: %v\n%s", err, out[max(0, len(out)-2000):])
	}
	e := &escapes{files: map[string]bool{}, moved: map[string]bool{}, local: map[string]bool{}}
	in := bufio.NewScanner(bytes.NewReader(out))
	in.Buffer(nil, 1<<24)
	for in.Scan() {
		at, text, ok := strings.Cut(in.Text(), ": ")
		file, where, place := strings.Cut(at, ".go:")
		if !ok || !place {
			continue
		}
		if !filepath.IsAbs(at) {
			at = filepath.Join(dir, at)
			file = filepath.Join(dir, file)
		}
		e.files[file+".go"] = true
		if name, ok := strings.CutPrefix(text, "moved to heap: "); ok {
			// A place far to the right comes without its column. A variable
			// of a generic function can come with the name of its package.
			line, _, _ := strings.Cut(where, ":")
			e.moved[file+".go:"+line+":"+name[strings.LastIndex(name, ".")+1:]] = true
		} else if strings.HasSuffix(text, " does not escape") {
			if _, seen := e.local[at]; !seen {
				e.local[at] = true
			}
		} else if strings.HasSuffix(text, " escapes to heap") {
			e.local[at] = false
		}
	}
	return e, in.Err()
}

var backward = regexp.MustCompile(`range slices\.Backward\((.+)\) \{`)

// plainLoops makes an overlay for the Go build where loops over
// slices.Backward go over the slice itself, as they do in the translation.
// The loop body is then no longer a function that everything escapes into. The
// rest of the line stays in its column, because the reports go by place.
func plainLoops(p *program, temp string) (string, error) {
	replace := map[string]string{}
	for _, q := range p.all {
		for _, file := range q.Files {
			name := p.fset.Position(file.Package).Filename
			if !strings.HasPrefix(name, q.Dir) {
				continue
			}
			text, err := os.ReadFile(name)
			if err != nil {
				return "", err
			}
			if !backward.Match(text) {
				continue
			}
			text = append(backward.ReplaceAll(text, []byte("range                ($1) {")), "\nvar _ = slices.Backward[[]int]\n"...)
			replace[name] = filepath.Join(temp, fmt.Sprintf("%d.go", len(replace)))
			if err := os.WriteFile(replace[name], text, 0o644); err != nil {
				return "", err
			}
		}
	}
	list, err := json.Marshal(map[string]any{"Replace": replace})
	if err != nil {
		return "", err
	}
	name := filepath.Join(temp, "overlay.json")
	return name, os.WriteFile(name, list, 0o644)
}

// inFrame says whether the value made at a place can live in the frame.
func (f *fn) inFrame(at token.Pos) bool {
	return f.c.escapes != nil && f.yield == nil && f.root != nil && !f.c.p.renamed(at) && f.c.escapes.local[f.c.p.place(at)]
}

// onStack says whether a boxed variable of this function can live in its
// stack frame.
func (f *fn) onStack(o types.Object, r *rep) bool {
	e, u := f.c.escapes, f.use[o]
	if e == nil || u == nil || f.yield != nil || f.root == nil || u.home != f.root {
		return false
	}
	// Go copies a variable that no longer changes into a closure, where this
	// translation keeps its address. So the closures have to stay local too. An
	// address only counts for Go if it isn't taken in code that never runs.
	if u.captured {
		if u.inRange && !u.addr {
			return false
		}
		for _, l := range u.lits {
			if !e.local[f.c.p.place(l.Pos())] {
				return false
			}
		}
	}
	// A return passes on the address of an array. Everything else copies it.
	if u.returned && r.holdsArray() || f.c.p.renamed(o.Pos()) {
		return false
	}
	from, to := f.c.p.fset.Position(o.Pos()), f.c.p.fset.Position(o.Pos())
	if u.clause != nil {
		// The report puts the variable of a type switch at a type in its case.
		from, to = f.c.p.fset.Position(u.clause.Case), f.c.p.fset.Position(u.clause.Colon)
	}
	for line := from.Line; line <= to.Line; line++ {
		if e.moved[fmt.Sprintf("%s:%d:%s", from.Filename, line, o.Name())] {
			return false
		}
	}
	return e.files[from.Filename]
}

// renamed says that a //line comment gives a place another name, which need not
// be the one in the compiler's report.
func (p *program) renamed(at token.Pos) bool {
	return p.fset.Position(at) != p.fset.PositionFor(at, false)
}

func (p *program) place(at token.Pos) string {
	q := p.fset.Position(at)
	return fmt.Sprintf("%s:%d:%d", q.Filename, q.Line, q.Column)
}

func (r *rep) holdsArray() bool {
	if r.k == kArray {
		return true
	}
	if r.k == kStruct {
		for _, x := range r.fields {
			if x.r.holdsArray() {
				return true
			}
		}
	}
	return false
}

// spot reserves words in the frame. The same words serve every time that the
// declaration runs, as they do in Go.
func (f *fn) spot(size int) string {
	at := plus("frame", f.frame)
	f.frame += size
	return at
}

// finish joins a header and a body. A function with a frame gets a wrapper
// that takes the frame and gives it back.
func (f *fn) finish(head string) string {
	if f.frame == 0 {
		return head + strings.Join(f.out, "\n") + "\n}"
	}
	inner := f.c.uniq("framed:"+f.name, f.name+"_in")
	open := strings.Index(head, "(")
	var args []string
	for _, p := range strings.Split(head[open+1:], ",")[1:] {
		name, _, _ := strings.Cut(p, ":")
		args = append(args, ","+name)
	}
	call := inner + "(frame" + strings.Join(args, "") + ")"
	result := strings.TrimSuffix(strings.TrimPrefix(f.out[0], ")->"), " = {")
	var b strings.Builder
	b.WriteString(head + f.out[0] + "\n")
	fmt.Fprintf(&b, "  let frame=enter_frame(%d)\n", f.frame)
	if f.res.k == kUnit {
		fmt.Fprintf(&b, "  %s\n  leave_frame(frame)\n}\n", call)
	} else {
		name := "result_"
		for strings.Contains(head, ","+name+":") {
			name += "_"
		}
		fmt.Fprintf(&b, "  let %s:%s=%s\n  leave_frame(frame)\n  %s\n}\n", name, result, call, name)
	}
	b.WriteString("fn " + inner + "(self:G,frame:usize" + strings.TrimPrefix(head[open:], "(self:G") + strings.Join(f.out, "\n") + "\n}")
	return b.String()
}

// wholes marks the variables whose value is used as a whole somewhere, or
// whose arrays are. It also says whether that's in a return.
func (f *fn) wholes(root ast.Node, local func(types.Object) types.Object, mark func(o types.Object, returned bool)) {
	info := f.q.Info
	var path []ast.Node
	ast.Inspect(root, func(n ast.Node) bool {
		if n == nil {
			path = path[:len(path)-1]
			return true
		}
		path = append(path, n)
		id, ok := n.(*ast.Ident)
		if !ok || info.Uses[id] == nil {
			return true
		}
		o := local(info.Uses[id])
		if o == nil {
			return true
		}
		var e ast.Expr = id
		returned := false
		for i := len(path) - 2; i >= 0; i-- {
			switch p := path[i].(type) {
			case *ast.ReturnStmt:
				returned = true
			case *ast.ParenExpr:
				e = p
				continue
			case *ast.SelectorExpr:
				s := info.Selections[p]
				if s == nil || p.X != e {
					return true
				}
				if s.Kind() == types.FieldVal {
					if s.Indirect() {
						return true
					}
					e = p
					continue
				}
				if sig, ok := s.Obj().Type().(*types.Signature); ok && sig.Recv() != nil {
					if _, ptr := types.Unalias(sig.Recv().Type()).(*types.Pointer); ptr {
						return true
					}
				}
			case *ast.IndexExpr:
				if p.X == e {
					if _, ok := f.typeOf(e).Underlying().(*types.Array); !ok {
						return true
					}
					e = p
					continue
				}
			case *ast.SliceExpr:
				if p.X == e {
					return true
				}
			case *ast.StarExpr, *ast.IncDecStmt, *ast.BinaryExpr: // A comparison only looks at it.
				return true
			case *ast.RangeStmt:
				if a, ok := f.typeOf(e).Underlying().(*types.Array); ok && p.X == e && !f.mayHoldArray(a.Elem()) {
					return true
				}
			case *ast.UnaryExpr:
				if p.Op == token.AND {
					return true
				}
			case *ast.AssignStmt:
				for _, l := range p.Lhs {
					if l == e {
						return true
					}
				}
			case *ast.CallExpr:
				if builtin(f.q.Info, p.Fun, "len") || builtin(f.q.Info, p.Fun, "cap") {
					return true
				}
			}
			break
		}
		if f.mayHoldArray(f.typeOf(e)) {
			mark(o, returned)
		}
		return true
	})
}

// mayHoldArray says yes for a type that lacks something in the overlay. Only
// the statement that needs the type can't be translated then.
func (f *fn) mayHoldArray(t types.Type) (yes bool) {
	defer func() {
		if r := recover(); r != nil {
			if _, ok := r.(unknown); !ok {
				panic(r)
			}
			yes = true
		}
	}()
	return f.c.rep(t).holdsArray()
}
