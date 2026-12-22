// Command graph describes what TypeScript's own binder builds, in the form
// that `sts graph` prints. It uses packages that are internal to TypeScript, so
// it has to be built inside a checkout. See apps/ts/README.md.
//
//	graph graph FILE
//	graph hash-graph LIST
package main

import (
	"bytes"
	"fmt"
	"os"
	"sort"
	"strconv"
	"strings"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/binder"
	"github.com/microsoft/TypeScript/tsc/internal/core"
	"github.com/microsoft/TypeScript/tsc/internal/parser"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
)

// Flow nodes and symbols get numbers in the order that the walk meets them, and
// each is described once, after the line that first mentions it.
type dump struct {
	out     bytes.Buffer
	flows   map[*ast.FlowNode]int
	symbols map[*ast.Symbol]int
	nextF   []*ast.FlowNode
	nextS   []*ast.Symbol
}

func (d *dump) num(x int) {
	d.out.WriteByte(' ')
	d.out.WriteString(strconv.Itoa(x))
}

func (d *dump) node(n *ast.Node) {
	if n == nil {
		d.num(0)
		return
	}
	d.num(int(n.Kind))
	d.num(n.Pos())
	d.num(n.End())
}

func (d *dump) flow(f *ast.FlowNode) {
	if f == nil {
		d.num(0)
		return
	}
	id := d.flows[f]
	if id == 0 {
		id = len(d.flows) + 1
		d.flows[f] = id
		d.nextF = append(d.nextF, f)
	}
	d.num(id)
}

func (d *dump) flowList(l *ast.FlowList) {
	for ; l != nil; l = l.Next {
		d.flow(l.Flow)
	}
}

func (d *dump) symbol(s *ast.Symbol) {
	if s == nil {
		d.num(0)
		return
	}
	id := d.symbols[s]
	if id == 0 {
		id = len(d.symbols) + 1
		d.symbols[s] = id
		d.nextS = append(d.nextS, s)
	}
	d.num(id)
}

// Private names carry the number of their class, and patterns that of their
// attributes. The name of a file's own symbol is the name of the file.
func plain(name string, s *ast.Symbol) string {
	if strings.HasPrefix(name, "\xfe#") {
		return "\xfe" + name[strings.IndexByte(name, '@')+1:]
	}
	if strings.HasPrefix(name, "\xfe\"") {
		return name[:strings.LastIndexByte(name, '@')+1]
	}
	if d := s.Declarations(); len(d) > 0 && d[0].Kind == ast.KindSourceFile {
		return "\xfemissing"
	}
	return name
}

// Names that no source can spell start with byte 254, which is printed as `%`.
func (d *dump) name(name string) {
	d.out.WriteByte(' ')
	if strings.HasPrefix(name, "\xfe") {
		d.out.WriteByte('%')
		name = name[1:]
	}
	d.out.WriteString(name)
}

func (d *dump) table(t ast.SymbolTable) {
	type entry struct {
		name string
		s    *ast.Symbol
	}
	all := make([]entry, 0, len(t))
	for name, s := range t {
		all = append(all, entry{plain(name, s), s})
	}
	first := func(s *ast.Symbol) int {
		if d := s.Declarations(); len(d) > 0 {
			return d[0].Pos()
		}
		return 0
	}
	sort.Slice(all, func(i, j int) bool {
		if all[i].name != all[j].name {
			return all[i].name < all[j].name
		}
		return first(all[i].s) < first(all[j].s)
	})
	d.num(len(all))
	for _, e := range all {
		d.name(e.name)
		d.symbol(e.s)
	}
}

func (d *dump) drain() {
	d.out.WriteByte('\n')
	for len(d.nextF) > 0 {
		f := d.nextF[0]
		d.nextF = d.nextF[1:]
		d.out.WriteString("flow")
		d.num(d.flows[f])
		d.num(int(f.Flags))
		switch {
		case f.Flags&ast.FlowFlagsLabel != 0:
			d.flowList(f.Antecedents)
		case f.Flags&ast.FlowFlagsSwitchClause != 0:
			data := f.Node.AsFlowSwitchClauseData()
			d.node(data.SwitchStatement)
			d.num(int(data.ClauseStart))
			d.num(int(data.ClauseEnd))
			d.flow(f.Antecedent)
		case f.Flags&ast.FlowFlagsReduceLabel != 0:
			data := f.Node.AsFlowReduceLabelData()
			d.flow(data.Target)
			d.flowList(data.Antecedents)
			d.flow(f.Antecedent)
		default:
			d.node(f.Node)
			d.flow(f.Antecedent)
		}
		d.out.WriteByte('\n')
	}
	for len(d.nextS) > 0 {
		s := d.nextS[0]
		d.nextS = d.nextS[1:]
		d.out.WriteString("symbol")
		d.num(d.symbols[s])
		d.num(int(s.Flags()))
		d.name(plain(s.Name(), s))
		d.symbol(s.Parent())
		d.symbol(s.ExportSymbol())
		d.node(s.ValueDeclaration())
		d.num(len(s.Declarations()))
		for _, n := range s.Declarations() {
			d.node(n)
		}
		d.table(s.Members())
		d.table(s.Exports())
		d.out.WriteByte('\n')
	}
}

func (d *dump) walk(n *ast.Node) {
	d.out.WriteString("node")
	d.node(n)
	d.num(int(n.Flags))
	var flow, end, returns *ast.FlowNode
	if data := n.FlowNodeData(); data != nil {
		flow = data.FlowNode
	}
	if data := n.BodyData(); data != nil {
		end = data.EndFlowNode
	}
	switch n.Kind {
	case ast.KindCaseClause, ast.KindDefaultClause:
		end = n.AsCaseOrDefaultClause().FallthroughFlowNode
	case ast.KindConstructor:
		returns = n.AsConstructorDeclaration().ReturnFlowNode
	case ast.KindFunctionDeclaration:
		returns = n.AsFunctionDeclaration().ReturnFlowNode
	case ast.KindFunctionExpression:
		returns = n.AsFunctionExpression().ReturnFlowNode
	case ast.KindClassStaticBlockDeclaration:
		returns = n.AsClassStaticBlockDeclaration().ReturnFlowNode
	}
	d.flow(flow)
	d.flow(end)
	d.flow(returns)
	var symbol, local *ast.Symbol
	if data := n.DeclarationData(); data != nil {
		symbol = data.Symbol
	}
	if data := n.ExportableData(); data != nil {
		local = data.LocalSymbol
	}
	d.symbol(symbol)
	d.symbol(local)
	if data := n.LocalsContainerData(); data != nil {
		d.node(data.NextContainer)
		d.table(data.Locals)
	} else {
		d.num(0)
		d.num(0)
	}
	d.drain()
	n.ForEachChild(func(c *ast.Node) bool {
		d.walk(c)
		return false
	})
}

func describe(path string) ([]byte, error) {
	src, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	src = bytes.TrimPrefix(src, []byte("\xef\xbb\xbf"))
	name := tspath.RootedFilePathFromAbsolute(path)
	file := parser.ParseSourceFile(ast.SourceFileParseOptions{FileName: name}, string(src), core.GetScriptKindFromFileName(name))
	binder.BindSourceFile(file)
	d := &dump{flows: map[*ast.FlowNode]int{}, symbols: map[*ast.Symbol]int{}}
	d.walk(file.AsNode())
	d.out.WriteString("file")
	d.num(file.SymbolCount)
	d.table(file.GlobalExports)
	for _, p := range file.PatternAmbientModules {
		d.symbol(p.Symbol)
	}
	d.drain()
	for _, e := range file.BindDiagnostics() {
		fmt.Fprintf(&d.out, "error %d %d %d\n", e.Code(), e.Pos(), e.End())
	}
	return d.out.Bytes(), nil
}

func main() {
	if len(os.Args) != 3 {
		fmt.Fprintln(os.Stderr, "usage: graph graph FILE | graph hash-graph LIST")
		os.Exit(2)
	}
	if os.Args[1] == "graph" {
		text, err := describe(os.Args[2])
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		os.Stdout.Write(text)
		return
	}
	list, err := os.ReadFile(os.Args[2])
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	for _, path := range strings.Fields(string(list)) {
		text, err := describe(path)
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		h := uint32(2166136261)
		for _, b := range text {
			h = h*16777619 + uint32(b)
		}
		fmt.Printf("%d 0 0 %s\n", h, path)
	}
}
