package main

import (
	"bufio"
	"bytes"
	"fmt"
	"go/ast"
	"go/token"
	"go/types"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

// Go's compiler knows which variables can outlive their function, and it says
// so when asked. The rest can share a stack here too, which matters because
// the translated heap never frees anything.
type escapes struct {
	files map[string]bool // files that the compiler reported on
	moved map[string]bool // places of variables that need the heap
	local map[string]bool // places of function literals that do not
}

func findEscapes(dir string, patterns ...string) (*escapes, error) {
	dir, err := filepath.Abs(dir)
	if err != nil {
		return nil, err
	}
	args := append([]string{"build", "-o", os.DevNull, "-tags=math_big_pure_go,purego", "-gcflags=all=-m -l"}, patterns...)
	cmd := exec.Command("go", args...)
	cmd.Dir = dir
	cmd.Env = append(os.Environ(), "CGO_ENABLED=0", "GOARCH=mips64le")
	out, err := cmd.CombinedOutput()
	if err != nil {
		return nil, fmt.Errorf("go build: %v\n%s", err, out[max(0, len(out)-2000):])
	}
	e := &escapes{files: map[string]bool{}, moved: map[string]bool{}, local: map[string]bool{}}
	in := bufio.NewScanner(bytes.NewReader(out))
	in.Buffer(nil, 1<<24)
	for in.Scan() {
		at, text, ok := strings.Cut(in.Text(), ": ")
		file, _, place := strings.Cut(at, ".go:")
		if !ok || !place {
			continue
		}
		if !filepath.IsAbs(at) {
			at = filepath.Join(dir, at)
			file = filepath.Join(dir, file)
		}
		e.files[file+".go"] = true
		if strings.HasPrefix(text, "moved to heap: ") {
			e.moved[at] = true
		} else if text == "func literal does not escape" {
			if _, seen := e.local[at]; !seen {
				e.local[at] = true
			}
		} else if text == "func literal escapes to heap" {
			e.local[at] = false
		}
	}
	return e, in.Err()
}

// onStack says whether a boxed variable of this function can live in its
// stack frame.
func (f *fn) onStack(o types.Object, r *rep) bool {
	e, u := f.c.escapes, f.use[o]
	if e == nil || u == nil || f.yield != nil || f.root == nil || u.home != f.root {
		return false
	}
	// Go copies a variable that no longer changes into a closure, where this
	// translation keeps its address. So the closures have to stay local too.
	if u.captured && !u.addr {
		if u.inRange {
			return false
		}
		for _, l := range u.lits {
			if !e.local[f.c.p.place(l.Pos())] {
				return false
			}
		}
	}
	// An array travels as its address, so it must not leave as a value.
	if u.whole && r.holdsArray() {
		return false
	}
	return e.files[f.c.p.fset.Position(o.Pos()).Filename] && !e.moved[f.c.p.place(o.Pos())]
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
		fmt.Fprintf(&b, "  let result_:%s=%s\n  leave_frame(frame)\n  result_\n}\n", result, call)
	}
	b.WriteString("fn " + inner + "(self:G,frame:usize" + strings.TrimPrefix(head[open:], "(self:G") + strings.Join(f.out, "\n") + "\n}")
	return b.String()
}

// wholes marks the variables whose value is used as a whole somewhere, or
// whose arrays are.
func (f *fn) wholes(root ast.Node, local func(*ast.Ident) types.Object, mark func(types.Object)) {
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
		o := local(id)
		if o == nil {
			return true
		}
		var e ast.Expr = id
		for i := len(path) - 2; i >= 0; i-- {
			switch p := path[i].(type) {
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
			case *ast.StarExpr, *ast.IncDecStmt:
				return true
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
				if b, ok := ast.Unparen(p.Fun).(*ast.Ident); ok && (b.Name == "len" || b.Name == "cap") {
					return true
				}
			}
			break
		}
		mark(o)
		return true
	})
}
