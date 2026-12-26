package incremental

import (
	"strconv"
	"strings"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
)

// A direct call that passed a variable of an accepted type still passes if
// the function accepts more types. Restrict this to primitive parameters
// and results. Overloads, inferred results, contextual typing of arguments,
// and using the function as a value all need another check.
func (x *spread) sameCalls(file *ast.SourceFile) bool {
	r, path := x.r, file.PathKey()
	names := x.changes[path]
	if len(names) != 2 || names[whole] || names[declared] || x.global[path] || r.joined()[path] != nil || len(file.ModuleAugmentations) != 0 {
		return false
	}
	name := ""
	for key := range names {
		if !strings.HasPrefix(key, inner) {
			name = key
		}
	}
	if name == "" || !names[inner+name] {
		return false
	}
	before, result := simpleFunction(r.old.program.GetSourceFileByPath(path), name)
	after, now := simpleFunction(file, name)
	if before == 0 || after == 0 || result != now || before == after {
		return false
	}
	// A narrowing is safe only if exactly these callers already passed
	// with the narrower parameter. Any intervening edit drops that fact.
	key := needs(path, name) + "\x00"
	if before&^after != 0 && r.old.accepted != key+strconv.Itoa(after) {
		return false
	}
	for _, u := range x.uses(path) {
		user := r.program.GetSourceFileByPath(u.user)
		if u.star || user == nil || user == file || len(r.old.lost.Keys[u.user]) != 0 || !r.onlyCalls(user, path, name) {
			return false
		}
	}
	r.accepted = key + strconv.Itoa(before)
	r.why("same calls to "+name+" in", path)
	return true
}

// simpleFunction returns a set of accepted primitives and the result kind,
// or zero for anything other than a single ordinary function.
func simpleFunction(file *ast.SourceFile, name string) (int, ast.Kind) {
	if file == nil || file.Symbol == nil || file.IsDeclarationFile || ast.IsSourceFileJS(file) {
		return 0, 0
	}
	symbol := file.Symbol.Exports()[name]
	if symbol == nil || len(symbol.Declarations()) != 1 {
		return 0, 0
	}
	f := symbol.Declarations()[0]
	if !ast.IsFunctionDeclaration(f) || f.Parent != file.AsNode() || f.Name() == nil || f.Name().Text() != name ||
		f.Body() == nil || f.AsFunctionDeclaration().AsteriskToken != nil || len(f.TypeParameters()) != 0 ||
		f.Modifiers() == nil || len(f.Modifiers().Nodes) != 1 || !ast.HasSyntacticModifier(f, ast.ModifierFlagsExport) ||
		len(f.Parameters()) != 1 || f.Type() == nil {
		return 0, 0
	}
	param := f.Parameters()[0].AsParameterDeclaration()
	if !ast.IsIdentifier(f.Parameters()[0].Name()) || param.Initializer != nil || param.Type == nil || param.QuestionToken != nil ||
		param.DotDotDotToken != nil || param.Modifiers() != nil || f.Parameters()[0].Name().Text() == "this" {
		return 0, 0
	}
	bit := func(t *ast.Node) int {
		switch t.Kind {
		case ast.KindBooleanKeyword:
			return 1
		case ast.KindNumberKeyword:
			return 2
		case ast.KindStringKeyword:
			return 4
		case ast.KindUndefinedKeyword:
			return 8
		case ast.KindLiteralType:
			if t.AsLiteralTypeNode().Literal.Kind == ast.KindNullKeyword {
				return 16
			}
		}
		return 0
	}
	if bit(f.Type()) == 0 && f.Type().Kind != ast.KindVoidKeyword {
		return 0, 0
	}
	types := []*ast.Node{param.Type}
	if ast.IsUnionTypeNode(param.Type) {
		types = param.Type.AsUnionTypeNode().Types.Nodes
	}
	mask := 0
	for _, t := range types {
		if bit(t) == 0 {
			return 0, 0
		}
		mask |= bit(t)
	}
	return mask, f.Type().Kind
}

func (r *Repeat) onlyCalls(file *ast.SourceFile, path tspath.PathKey, name string) bool {
	if ast.IsSourceFileJS(file) || file.IsDeclarationFile || r.program.SkipTypeChecking(file, false) ||
		strings.Contains(file.Text(), "@ts-") || len(file.ModuleAugmentations) != 0 {
		return false
	}
	modules := map[tspath.PathKey]bool{path: true}
	var imported *ast.Node
	for _, spec := range file.Imports() {
		if !r.leads(file, spec, modules) {
			continue
		}
		if !ast.IsImportDeclaration(spec.Parent) {
			return false
		}
		clause := spec.Parent.AsImportDeclaration().ImportClause
		if clause == nil || clause.IsTypeOnly() || clause.Name() != nil {
			return false
		}
		list := clause.AsImportClause().NamedBindings
		if list == nil || !ast.IsNamedImports(list) {
			return false
		}
		for _, item := range list.Elements() {
			if item.PropertyNameOrName().Text() == name {
				if imported != nil || item.IsTypeOnly() || item.Name().Text() != name {
					return false
				}
				imported = item
			}
		}
	}
	var other func(*ast.Node) bool
	other = func(n *ast.Node) bool {
		if n == imported {
			return false
		}
		if ast.IsIdentifier(n) && n.Text() == name {
			call := n.Parent
			if !ast.IsCallExpression(call) || call.Expression() != n || len(call.Arguments()) != 1 || len(call.TypeArguments()) != 0 {
				return true
			}
			arg := call.Arguments()[0]
			for ast.IsPropertyAccessExpression(arg) {
				arg = arg.Expression()
			}
			return !ast.IsIdentifier(arg) && !ast.IsStringOrNumericLiteralLike(arg) && !ast.IsBooleanLiteral(arg)
		}
		return n.ForEachChild(other)
	}
	return imported != nil && !other(file.AsNode())
}
