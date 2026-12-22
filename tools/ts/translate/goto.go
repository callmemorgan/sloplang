package main

import (
	"go/ast"
	"go/token"
)

// lowerGotos turns a goto that jumps forward into a break. The statements
// between the first goto and its label go into a switch with one clause:
//
//	outer: switch { default: if bad { break outer }; work() }
//
// Go does not let a goto skip a declaration, so nothing after the label can
// need a variable from inside. Any other goto stays, and is then reported.
func lowerGotos(root ast.Node) {
	ast.Inspect(root, func(n ast.Node) bool {
		switch n := n.(type) {
		case *ast.BlockStmt:
			n.List = lowerIn(n.List)
		case *ast.CaseClause:
			n.Body = lowerIn(n.Body)
		}
		return true
	})
}

func lowerIn(list []ast.Stmt) []ast.Stmt {
	for i := 0; i < len(list); i++ {
		l, ok := list[i].(*ast.LabeledStmt)
		if !ok {
			continue
		}
		first := i
		for k := i - 1; k >= 0; k-- {
			if jumps(list[k], l.Label.Name) {
				first = k
			}
		}
		if first == i || jumps(l.Stmt, l.Label.Name) || leaks(list[first:i]) {
			continue
		}
		for _, s := range list[first:i] {
			ast.Inspect(s, func(n ast.Node) bool {
				if b, ok := n.(*ast.BranchStmt); ok && b.Tok == token.GOTO && b.Label.Name == l.Label.Name {
					b.Tok = token.BREAK
				}
				return true
			})
		}
		clause := &ast.CaseClause{Case: list[first].Pos(), Colon: list[first].Pos(), Body: append([]ast.Stmt{}, list[first:i]...)}
		sw := &ast.SwitchStmt{Switch: list[first].Pos(), Body: &ast.BlockStmt{Lbrace: list[first].Pos(), List: []ast.Stmt{clause}, Rbrace: l.Pos()}}
		out := append([]ast.Stmt{}, list[:first]...)
		out = append(out, &ast.LabeledStmt{Label: l.Label, Colon: l.Colon, Stmt: sw}, l)
		list = append(out, list[i+1:]...)
		i = first + 1
	}
	return list
}

func jumps(s ast.Stmt, label string) bool {
	found := false
	ast.Inspect(s, func(n ast.Node) bool {
		if b, ok := n.(*ast.BranchStmt); ok && b.Tok == token.GOTO && b.Label.Name == label {
			found = true
		}
		return true
	})
	return found
}

// leaks is true when a bare break leaves the list, because a switch around the
// list would catch it.
func leaks(list []ast.Stmt) bool {
	found := false
	for _, s := range list {
		ast.Inspect(s, func(n ast.Node) bool {
			switch n := n.(type) {
			case *ast.ForStmt, *ast.RangeStmt, *ast.SwitchStmt, *ast.TypeSwitchStmt, *ast.SelectStmt, *ast.FuncLit:
				return false
			case *ast.BranchStmt:
				found = found || n.Tok == token.BREAK && n.Label == nil
			}
			return true
		})
	}
	return found
}
