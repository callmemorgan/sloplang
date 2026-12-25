package incremental

import (
	"context"
	"maps"
	"slices"
	"strconv"
	"strings"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/checker"
	"github.com/microsoft/TypeScript/tsc/internal/compiler"
	"github.com/microsoft/TypeScript/tsc/internal/scanner"
)

// An edit can only change errors in other files if those files can see it. They
// can see most of the source text, apart from
//
//   - the body of a function, but the type of its result if that isn't written
//   - the first value of a variable or property, but its type if that isn't
//     written, and the value itself if it could be a constant
//   - a declaration that isn't exported and that nothing visible names
//   - other statements.
//
// A declaration file has too little for this. It looks the same for
// `f = () => c ? 1 : 2` and `f = (): 1 | 2 => c ? 1 : 2`, for example. But
// `let x = f()` in another file is any number only for the first one.
type visible struct {
	file  *ast.SourceFile
	at    int // where the next piece of text starts
	text  []byte
	names map[string]bool // that the text and the types so far mention
	types []*ast.Node     // see checker.DescribeTypes
	parts []part
	fails bool
}

// A part is a statement or an imported name.
type part struct {
	hash  string
	names map[string]bool // that it mentions
	gives []string        // that it declares
	spots []int           // see checker.DescribeTypes
}

// mostExports limits the work of comparing the exports of a file one by one.
const mostExports = 500

// declared stands for everything that a file adds to other modules or to the
// global scope. A name after placed is that of a statement that other files can
// see something of. Those have the same order as in the file.
const (
	declared = "\x01"
	placed   = "\x02"
)

// writeVisible has a line for each name that a file exports: the name, a hash of
// all that other files could find out through it, and where the declarations are
// that this includes. The result is empty if there is no telling.
func writeVisible(ctx context.Context, p *compiler.Program, file *ast.SourceFile) string {
	if ast.IsSourceFileJS(file) || file.IsDeclarationFile || !ast.IsExternalModule(file) || file.Symbol == nil {
		return ""
	}
	exports := file.Symbol.Exports()
	if len(exports) > mostExports {
		return ""
	}
	c, done := p.GetTypeCheckerForFile(ctx, file)
	defer done()
	s := &snapshot{options: p.Options()}
	v := &visible{file: file, names: map[string]bool{}}
	statements := file.Statements.Nodes
	parts := map[*ast.Node]*part{}
	// The text of an error can depend on whether a type is exported, and so can
	// errors about declaration files.
	also := map[string]string{}
	for _, statement := range statements {
		if ast.IsExportDeclaration(statement) && statement.AsExportDeclaration().ModuleSpecifier == nil && statement.AsExportDeclaration().ExportClause != nil {
			for _, element := range statement.AsExportDeclaration().ExportClause.Elements() {
				also[element.PropertyNameOrName().Text()] += " as " + element.Name().Text()
			}
		} else if ast.IsExportAssignment(statement) && ast.IsIdentifier(statement.Expression()) {
			also[statement.Expression().Text()] += " as default"
		}
	}
	all, left := map[string]bool{}, checker.LargestShape
	for again := true; again; {
		again = false
		v.names = all
		for _, statement := range statements {
			if parts[statement] != nil || !v.reached(statement) {
				continue
			}
			again = true
			v.names, v.text, v.types = map[string]bool{}, nil, nil
			v.at = scanner.GetTokenPosOfNode(statement, file, false)
			v.visit(statement)
			v.text = append(v.text, file.Text()[v.at:statement.End()]...)
			text, spots, ok := c.DescribeTypes(v.types, v.names, &left)
			if !ok {
				return ""
			}
			v.text = append(append(v.text, '\n'), text...)
			for _, name := range checker.DeclaredNames(statement) {
				v.text = append(v.text, also[name]...)
			}
			parts[statement] = &part{hash: s.computeHash(string(v.text)), names: v.names, spots: spots}
			maps.Copy(all, v.names)
			v.names = all
		}
	}
	if v.fails {
		return ""
	}
	for _, statement := range statements {
		if ast.IsImportDeclaration(statement) {
			v.imports(s, statement)
		}
	}
	// The order of imports makes no difference.
	slices.SortFunc(v.parts, func(a, b part) int { return strings.Compare(a.hash, b.hash) })
	for _, statement := range statements {
		if one := parts[statement]; one != nil {
			one.gives = checker.DeclaredNames(statement)
			v.parts = append(v.parts, *one)
		}
	}
	given := map[string][]int{} // the parts that declare a name
	for i, one := range v.parts {
		for _, name := range one.gives {
			given[name] = append(given[name], i)
		}
	}
	var lines []string
	for name, symbol := range exports {
		if strings.ContainsAny(name, "\x00\x01\x02\n") {
			return ""
		}
		text, start, spots := "", map[string]bool{}, []int(nil)
		for _, declaration := range symbol.Declarations() {
			if ast.IsExportSpecifier(declaration) {
				from := declaration.Parent.Parent.AsExportDeclaration()
				text += file.Text()[declaration.Pos():declaration.End()]
				if from.IsTypeOnly {
					text += " type"
				}
				if from.ModuleSpecifier != nil {
					text += file.Text()[from.ModuleSpecifier.Pos():from.AsNode().End()]
				} else {
					start[declaration.PropertyNameOrName().Text()] = true
				}
				continue
			}
			for declaration.Parent.Kind != ast.KindSourceFile {
				declaration = declaration.Parent
			}
			one := parts[declaration]
			if one == nil {
				return ""
			}
			text += one.hash
			spots = append(spots, one.spots...)
			maps.Copy(start, one.names)
			for _, name := range one.gives {
				start[name] = true
			}
		}
		lines = append(lines, v.line(s, name, text, spots, start, given))
	}
	text, start, spots := "", map[string]bool{}, []int(nil)
	for _, statement := range statements {
		if adds(statement) {
			text += parts[statement].hash
			spots = append(spots, parts[statement].spots...)
			maps.Copy(start, parts[statement].names)
		}
	}
	if text != "" {
		lines = append(lines, v.line(s, declared, text, spots, start, given))
	}
	slices.Sort(lines)
	seen := map[string]int{}
	for _, statement := range statements {
		if parts[statement] != nil {
			name := strings.Join(checker.DeclaredNames(statement), " ")
			seen[name]++
			lines = append(lines, placed+name+" "+strconv.Itoa(seen[name])+"\x00\x00\n")
		}
	}
	return "\n" + strings.Join(lines, "")
}

// line writes what other files can find out through a name.
func (v *visible) line(s *snapshot, name, text string, spots []int, start map[string]bool, given map[string][]int) string {
	behind, more := v.behind(start, given)
	line := name + "\x00" + s.computeHash(text+behind) + "\x00"
	for _, spot := range append(spots, more...) {
		line += strconv.Itoa(spot) + " "
	}
	return line + "\n"
}

// changedNames lists the exports that differ between two results of
// writeVisible. It says no if one of them is empty, or if two declarations have
// changed places. The members of a union have the order of their declarations,
// and that can decide which one the checker picks.
func changedNames(before, after string) (names []string, ok bool) {
	if before == "" || after == "" {
		return nil, false
	}
	type line struct{ hash, spots string }
	lines := func(text string) (map[string]line, []string) {
		all, order := map[string]line{}, []string(nil)
		for _, one := range strings.Split(text, "\n") {
			if name, rest, found := strings.Cut(one, "\x00"); found {
				hash, spots, _ := strings.Cut(rest, "\x00")
				all[name] = line{hash, spots}
				if strings.HasPrefix(name, placed) {
					order = append(order, name)
				}
			}
		}
		return all, order
	}
	old, first := lines(before)
	next, second := lines(after)
	var from, to []int // where the same declarations are in both
	for name, line := range next {
		if was, found := old[name]; found && was.hash == line.hash {
			from, to = appendNumbers(from, was.spots), appendNumbers(to, line.spots)
		} else if !strings.HasPrefix(name, placed) {
			names = append(names, name)
		}
	}
	for name := range old {
		if _, found := next[name]; !found && !strings.HasPrefix(name, placed) {
			names = append(names, name)
		}
	}
	missing := func(from map[string]line) func(string) bool {
		return func(name string) bool { _, found := from[name]; return !found }
	}
	return names, slices.Equal(slices.DeleteFunc(first, missing(next)), slices.DeleteFunc(second, missing(old))) && sameOrder(from, to)
}

func appendNumbers(to []int, text string) []int {
	for _, digits := range strings.Fields(text) {
		n, _ := strconv.Atoi(digits)
		to = append(to, n)
	}
	return to
}

// sameOrder says whether two lists of places have the same order.
func sameOrder(from, to []int) bool {
	if len(from) != len(to) {
		return false
	}
	order := make([]int, len(from))
	for i := range order {
		order[i] = i
	}
	slices.SortFunc(order, func(a, b int) int { return from[a] - from[b] })
	for i := 1; i < len(order); i++ {
		a, b := order[i-1], order[i]
		if to[a] > to[b] || (from[a] == from[b]) != (to[a] == to[b]) {
			return false
		}
	}
	return true
}

// behind joins the hashes and the places of all parts that some names lead to.
func (v *visible) behind(names map[string]bool, given map[string][]int) (hashes string, spots []int) {
	found := make([]bool, len(v.parts))
	var queue []int
	add := func(names map[string]bool) {
		for name := range names {
			for _, i := range given[name] {
				if !found[i] {
					found[i] = true
					queue = append(queue, i)
				}
			}
		}
	}
	add(names)
	for len(queue) > 0 {
		i := queue[len(queue)-1]
		queue = queue[:len(queue)-1]
		add(v.parts[i].names)
	}
	var text strings.Builder
	for i, one := range v.parts {
		if found[i] {
			text.WriteString(one.hash)
			spots = append(spots, one.spots...)
		}
	}
	return text.String(), spots
}

// imports makes a part of each name that a statement imports. So importing one
// more name doesn't change what other files see.
func (v *visible) imports(s *snapshot, statement *ast.Node) {
	declaration := statement.AsImportDeclaration()
	if declaration.ImportClause == nil {
		return
	}
	clause := declaration.ImportClause.AsImportClause()
	from := v.file.Text()[declaration.ModuleSpecifier.Pos():statement.End()]
	if declaration.ImportClause.IsTypeOnly() {
		from += " type"
	}
	add := func(name *ast.Node, text string) {
		v.parts = append(v.parts, part{hash: s.computeHash("import " + text + " from" + from), gives: []string{name.Text()}})
	}
	if name := declaration.ImportClause.Name(); name != nil {
		add(name, "default "+name.Text())
	}
	if bindings := clause.NamedBindings; bindings != nil && ast.IsNamespaceImport(bindings) {
		add(bindings.Name(), "* "+bindings.Name().Text())
	} else if bindings != nil {
		for _, element := range bindings.Elements() {
			text := element.PropertyNameOrName().Text() + " " + element.Name().Text()
			if element.IsTypeOnly() {
				text += " type"
			}
			add(element.Name(), text)
		}
	}
}

// reached says whether other files can see something of a statement.
func (v *visible) reached(statement *ast.Node) bool {
	switch statement.Kind {
	case ast.KindExportDeclaration, ast.KindExportAssignment:
		return true
	case ast.KindImportDeclaration:
		return false // see imports
	case ast.KindVariableStatement:
		if ast.HasSyntacticModifier(statement, ast.ModifierFlagsExport) {
			return true
		}
		for _, declaration := range statement.AsVariableStatement().DeclarationList.AsVariableDeclarationList().Declarations.Nodes {
			if v.named(declaration.Name()) {
				return true
			}
		}
	case ast.KindFunctionDeclaration, ast.KindClassDeclaration, ast.KindInterfaceDeclaration, ast.KindTypeAliasDeclaration,
		ast.KindEnumDeclaration, ast.KindModuleDeclaration, ast.KindImportEqualsDeclaration:
		return ast.HasSyntacticModifier(statement, ast.ModifierFlagsExport) || statement.Name() == nil || adds(statement) || v.named(statement.Name())
	default:
		v.fails = v.fails || v.hoists(statement)
	}
	return false
}

// adds says whether a statement is `declare global` or `declare module "x"`.
func adds(statement *ast.Node) bool {
	return ast.IsModuleDeclaration(statement) && (ast.IsStringLiteral(statement.Name()) || ast.IsGlobalScopeAugmentation(statement))
}

// hoists says whether a statement such as `if` has a `var` with a visible name.
func (v *visible) hoists(node *ast.Node) bool {
	if ast.IsVariableDeclarationList(node) && node.Flags&ast.NodeFlagsBlockScoped == 0 {
		for _, declaration := range node.AsVariableDeclarationList().Declarations.Nodes {
			if v.named(declaration.Name()) {
				return true
			}
		}
	}
	return !ast.IsFunctionLike(node) && node.ForEachChild(v.hoists)
}

// named says whether something visible has one of the names in a node.
func (v *visible) named(node *ast.Node) bool {
	if ast.IsIdentifier(node) {
		return v.names[node.Text()]
	}
	return node.ForEachChild(v.named)
}

func letter(b byte) bool {
	return b == '_' || b == '$' || b >= '0' && b <= '9' || b >= 'A' && b <= 'Z' || b >= 'a' && b <= 'z'
}

// visit finds the parts of visible text that other files don't see.
func (v *visible) visit(node *ast.Node) bool {
	var hidden *ast.Node
	switch {
	case ast.IsIdentifier(node):
		if !ofMember(node) {
			v.names[node.Text()] = true
		}
	case ast.IsTypeQueryNode(node) || ast.IsComputedPropertyName(node):
		// Its type depends on the assignments before it.
		v.types = append(v.types, node)
	case ast.IsClassLike(node):
		if ast.GetClassExtendsHeritageElement(node) != nil {
			v.types = append(v.types, node)
		}
	case ast.IsConstructorDeclaration(node) || ast.IsClassStaticBlockDeclaration(node):
		// An assignment in it can give a property its type.
		if ast.IsClassLike(node.Parent) && !slices.ContainsFunc(node.Parent.Members(), func(member *ast.Node) bool {
			return ast.IsPropertyDeclaration(member) && member.Type() == nil && member.Initializer() == nil
		}) {
			if ast.IsClassStaticBlockDeclaration(node) {
				hidden = node.AsClassStaticBlockDeclaration().Body
			} else if typed(node) {
				hidden = node.Body()
			}
		}
	case ast.IsFunctionLikeDeclaration(node):
		if hidden = node.Body(); hidden != nil && !typed(node) {
			v.types = append(v.types, node)
		}
		v.members(node)
	case ast.IsParameterDeclaration(node) && node.Type() != nil:
		hidden = node.Initializer()
	case ast.IsVariableDeclaration(node) || ast.IsPropertyDeclaration(node):
		if value := node.Initializer(); value != nil && !constant(value) && (node.Type() != nil || !hasClass(value)) {
			hidden = value
		}
		if node.Type() == nil || ast.IsBindingPattern(node.Name()) {
			v.open(node)
		} else if ast.IsVariableDeclaration(node) && hidden != nil {
			v.types = append(v.types, node)
		}
		v.members(node)
		v.members(node.Initializer())
	case ast.IsExportAssignment(node):
		if value := node.Expression(); !constant(value) && !hasClass(value) {
			hidden = value
		}
		v.types = append(v.types, node)
	}
	node.ForEachChild(func(child *ast.Node) bool {
		if child != hidden {
			v.visit(child)
			return false
		}
		from := scanner.GetTokenPosOfNode(child, v.file, false)
		v.text = append(append(v.text, v.file.Text()[v.at:from]...), '~')
		v.at = child.End()
		return false
	})
	return false
}

// ofMember says whether a name can only be that of a member, as x is in `a.x`
// and `{ x: 1 }`.
func ofMember(name *ast.Node) bool {
	switch of := name.Parent; of.Kind {
	case ast.KindPropertyAccessExpression, ast.KindPropertyAssignment, ast.KindPropertySignature, ast.KindPropertyDeclaration, ast.KindMethodSignature,
		ast.KindMethodDeclaration, ast.KindGetAccessor, ast.KindSetAccessor, ast.KindEnumMember, ast.KindNamedTupleMember:
		return of.Name() == name
	case ast.KindQualifiedName:
		return of.AsQualifiedName().Right == name
	}
	return false
}

// typed says whether a function has all of its types in the source.
func typed(node *ast.Node) bool {
	for _, parameter := range node.Parameters() {
		if parameter.Type() == nil {
			return false
		}
	}
	return node.Type() != nil || ast.IsSetAccessorDeclaration(node) || ast.IsConstructorDeclaration(node)
}

// open asks for the type of a declaration, or of each name in a pattern.
func (v *visible) open(node *ast.Node) {
	if name := node.Name(); name == nil {
		return // left out of the pattern
	} else if ast.IsBindingPattern(name) {
		for _, element := range name.Elements() {
			v.open(element)
		}
		return
	}
	v.types = append(v.types, node)
}

// members asks for the type of a function that gets members from other
// statements, as in `f.x = 1`.
func (v *visible) members(node *ast.Node) {
	if node == nil || node.Symbol() == nil {
		return
	}
	for name, one := range node.Symbol().Exports() {
		if one.Flags()&ast.SymbolFlagsAssignment != 0 || name == ast.InternalSymbolNameAssignmentDeclaration {
			v.types = append(v.types, node)
			return
		}
	}
}

// constant says whether Go could work out a value, which enums and types use
// even if it comes from another file.
func constant(node *ast.Node) bool {
	switch node.Kind {
	case ast.KindStringLiteral, ast.KindNoSubstitutionTemplateLiteral, ast.KindNumericLiteral, ast.KindBigIntLiteral, ast.KindIdentifier,
		ast.KindTrueKeyword, ast.KindFalseKeyword, ast.KindNullKeyword:
		return true
	case ast.KindPropertyAccessExpression, ast.KindParenthesizedExpression:
		return constant(node.Expression())
	case ast.KindElementAccessExpression:
		return constant(node.Expression()) && constant(node.AsElementAccessExpression().ArgumentExpression)
	case ast.KindPrefixUnaryExpression:
		return constant(node.AsPrefixUnaryExpression().Operand)
	case ast.KindBinaryExpression:
		return constant(node.AsBinaryExpression().Left) && constant(node.AsBinaryExpression().Right)
	case ast.KindTemplateExpression:
		for _, span := range node.AsTemplateExpression().TemplateSpans.Nodes {
			if !constant(span.Expression()) {
				return false
			}
		}
		return true
	}
	return false
}

// hasClass looks for class expressions outside of functions.
func hasClass(node *ast.Node) bool {
	return node.Kind == ast.KindClassExpression || !ast.IsFunctionLike(node) && node.ForEachChild(hasClass)
}
