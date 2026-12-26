package incremental

import (
	"context"
	"maps"
	"slices"
	"strconv"
	"strings"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/checker"
	"github.com/microsoft/TypeScript/tsc/internal/core"
	"github.com/microsoft/TypeScript/tsc/internal/scanner"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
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
	r     *Repeat
	file  *ast.SourceFile
	at    int // where the next piece of text starts
	text  []byte
	names map[string]bool // that the text and the types so far mention
	types []*ast.Node     // see checker.DescribeTypes
	parts []part
	far   map[string]bool // see part
	fails bool
	// What `import * as x` calls the modules that the file only uses as in x.name.
	spaces map[string][]tspath.PathKey
	// The modules that the statement adds to. It can use their names.
	inside []tspath.PathKey
}

// A part is a statement or an imported name.
type part struct {
	hash  string
	names map[string]bool // that it mentions
	gives []string        // that it declares
	spots []int           // see checker.DescribeTypes
	far   map[string]bool // what it needs from other files, see needs
	taken bool            // the name is from an import
}

// needs is how a part names something in another file: the path and an export, a
// statement there after inner, or everything.
func needs(path tspath.PathKey, name string) string { return string(path) + "\x00" + name }

// A name after perhaps doesn't have to be one of that file.
const (
	whole   = "*"
	perhaps = "\x04"
)

// taken gives what a file needs that imports a name from another one. The default
// export of some modules can be all of the module.
func (r *Repeat) taken(path tspath.PathKey, name string) string {
	if to := r.program.GetSourceFileByPath(path); name == ast.InternalSymbolNameDefault && to != nil && r.allIsDefault(to) {
		return whole
	}
	return name
}

// allIsDefault says whether the default export of a module can be all of it. That
// goes for CommonJS modules and declaration files.
func (r *Repeat) allIsDefault(file *ast.SourceFile) bool {
	return file.IsDeclarationFile || ast.IsSourceFileJS(file) || r.program.GetImpliedNodeFormatForEmit(file) == core.ModuleKindCommonJS
}

// mostExports limits the work of comparing the exports of a file one by one.
const mostExports = 500

// declared stands for everything that a file adds to other modules or to the
// global scope. A name after placed is that of a statement that other files can
// see something of. Those have the same order as in the file. A name after inner
// is one that a statement declares, whether or not the file exports it.
const (
	declared = "\x01"
	placed   = "\x02"
	inner    = "\x03"
)

// writeVisible has a line for each name that a file exports or that something
// visible in it declares: the name, a hash of all that other files could find out
// through it, and where the declarations are that this includes. The result is
// empty if there is no telling. If far isn't nil, it gets what each name needs
// from other files.
func (r *Repeat) writeVisible(ctx context.Context, file *ast.SourceFile, far map[string]map[string]bool) string {
	p := r.program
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
	v := &visible{r: r, file: file, names: map[string]bool{}, spaces: map[string][]tspath.PathKey{}}
	for _, statement := range file.Statements.Nodes {
		if name := namespace(statement); name != "" && far != nil && r.onlyNames(file, name) {
			r.modules(file, statement.AsImportDeclaration().ModuleSpecifier, func(path tspath.PathKey) { v.spaces[name] = append(v.spaces[name], path) })
		}
	}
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
	all, left, before := map[string]bool{}, checker.LargestShape, c.TotalInstantiationCount
	for again := true; again; {
		again = false
		v.names = all
		for _, statement := range statements {
			if parts[statement] != nil || !v.reached(statement) {
				continue
			}
			again = true
			v.names, v.text, v.types, v.far = map[string]bool{}, nil, nil, nil
			var nodes map[*ast.Node]bool
			if far != nil {
				v.far, nodes = map[string]bool{}, map[*ast.Node]bool{}
			}
			v.at, v.inside = scanner.GetTokenPosOfNode(statement, file, false), nil
			if far != nil && adds(statement) && ast.IsStringLiteral(statement.Name()) {
				r.modules(file, statement.Name(), func(path tspath.PathKey) { v.inside = append(v.inside, path) })
			}
			v.visit(statement)
			v.text = append(v.text, file.Text()[v.at:statement.End()]...)
			named := map[string]bool{}
			text, spots, ok := c.DescribeTypes(v.types, named, nodes, &left, before)
			if !ok {
				return ""
			}
			for name := range named {
				v.names[name] = true
				for _, path := range v.spaces[name] {
					v.far[needs(path, whole)] = true
				}
			}
			v.text = append(append(v.text, '\n'), text...)
			for _, name := range checker.DeclaredNames(statement) {
				v.text = append(v.text, also[name]...)
			}
			for node := range nodes {
				path := r.key(ast.GetSourceFileOfNode(node).PathKey())
				names := []string{whole}
				if declared := checker.DeclaredNames(node); len(declared) > 0 {
					names = declared
				}
				for _, name := range names {
					if name != whole {
						name = inner + name
					}
					v.far[needs(path, name)] = true
				}
			}
			if clause := exportClause(statement); far != nil && clause != nil && ast.IsNamespaceExport(clause) {
				r.modules(file, statement.AsExportDeclaration().ModuleSpecifier, func(path tspath.PathKey) { v.far[needs(path, whole)] = true })
			}
			parts[statement] = &part{hash: s.computeHash(string(v.text)), names: v.names, spots: spots, far: v.far}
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
		if strings.ContainsAny(name, "\x00\x01\x02\x03\x04\n") {
			return ""
		}
		text, start, spots, own := "", map[string]bool{}, []int(nil), map[string]bool{}
		for _, declaration := range symbol.Declarations() {
			if ast.IsExportSpecifier(declaration) {
				from := declaration.Parent.Parent.AsExportDeclaration()
				text += file.Text()[declaration.Pos():declaration.End()]
				if from.IsTypeOnly {
					text += " type"
				}
				if from.ModuleSpecifier != nil {
					text += file.Text()[from.ModuleSpecifier.Pos():from.AsNode().End()]
					if far != nil {
						r.modules(file, from.ModuleSpecifier, func(path tspath.PathKey) {
							own[needs(path, r.taken(path, declaration.PropertyNameOrName().Text()))] = true
						})
					}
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
			maps.Copy(own, one.far)
			maps.Copy(start, one.names)
			for _, name := range one.gives {
				start[name] = true
			}
		}
		lines = append(lines, v.line(s, name, text, spots, start, given, own, far))
	}
	for name, parts := range given {
		if !imported(v.parts, parts) {
			lines = append(lines, v.line(s, inner+name, "", nil, map[string]bool{name: true}, given, map[string]bool{}, far))
		}
	}
	text, start, spots, own := "", map[string]bool{}, []int(nil), map[string]bool{}
	for _, statement := range statements {
		if adds(statement) {
			text += parts[statement].hash
			spots = append(spots, parts[statement].spots...)
			maps.Copy(own, parts[statement].far)
			maps.Copy(start, parts[statement].names)
		}
	}
	if text != "" {
		lines = append(lines, v.line(s, declared, text, spots, start, given, own, far))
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

// imported says whether some parts are all names that the file imports.
func imported(all []part, parts []int) bool {
	for _, i := range parts {
		if !all[i].taken {
			return false
		}
	}
	return true
}

// line writes what other files can find out through a name. own is what its own
// text needs from other files.
func (v *visible) line(s *snapshot, name, text string, spots []int, start map[string]bool, given map[string][]int, own map[string]bool, far map[string]map[string]bool) string {
	behind, more := v.behind(start, given, own)
	if far != nil {
		far[name] = own
	}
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

// behind joins the hashes and the places of all parts that some names lead to. It
// adds what they need from other files to far.
func (v *visible) behind(names map[string]bool, given map[string][]int, far map[string]bool) (hashes string, spots []int) {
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
			maps.Copy(far, one.far)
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
	var paths []tspath.PathKey
	if v.far != nil {
		v.r.modules(v.file, declaration.ModuleSpecifier, func(path tspath.PathKey) { paths = append(paths, path) })
	}
	add := func(name *ast.Node, text, takes string) {
		one := part{hash: s.computeHash("import " + text + " from" + from), gives: []string{name.Text()}, taken: true, far: map[string]bool{}}
		if v.spaces[name.Text()] == nil {
			for _, path := range paths {
				one.far[needs(path, v.r.taken(path, takes))] = true
			}
		}
		v.parts = append(v.parts, one)
	}
	if name := declaration.ImportClause.Name(); name != nil {
		add(name, "default "+name.Text(), "default")
	}
	if bindings := clause.NamedBindings; bindings != nil && ast.IsNamespaceImport(bindings) {
		add(bindings.Name(), "* "+bindings.Name().Text(), whole)
	} else if bindings != nil {
		for _, element := range bindings.Elements() {
			text := element.PropertyNameOrName().Text() + " " + element.Name().Text()
			if element.IsTypeOnly() {
				text += " type"
			}
			add(element.Name(), text, element.PropertyNameOrName().Text())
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
			if v.far != nil {
				v.member(node)
			}
		}
	case v.far != nil && (ast.IsImportTypeNode(node) || ast.IsExternalModuleReference(node) || ast.IsCallExpression(node)):
		// `import("./a").A`, `import a = require("./a")` and the like.
		v.modules(node)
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
		} else if ast.IsVariableDeclaration(node) && couldName(node.Initializer()) {
			v.types = append(v.types, node)
		}
		v.members(node)
		v.members(node.Initializer())
	case ast.IsEnumMember(node) && couldName(node.Initializer()):
		v.types = append(v.types, node)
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

// member notes which name in a module the text uses, as in `space.name`.
func (v *visible) member(name *ast.Node) {
	for _, path := range v.inside {
		v.far[needs(path, perhaps+name.Text())] = true
	}
	paths := v.spaces[name.Text()]
	if paths == nil {
		return
	}
	takes := whole
	switch of := name.Parent; of.Kind {
	case ast.KindPropertyAccessExpression:
		takes = of.Name().Text()
	case ast.KindQualifiedName:
		takes = of.AsQualifiedName().Right.Text()
	}
	for _, path := range paths {
		v.far[needs(path, v.r.taken(path, takes))] = true
	}
}

// modules notes that the text needs all of the modules that a node names.
func (v *visible) modules(node *ast.Node) {
	for _, specifier := range v.file.Imports() {
		if specifier.Pos() >= node.Pos() && specifier.End() <= node.End() {
			v.r.modules(v.file, specifier, func(path tspath.PathKey) { v.far[needs(path, whole)] = true })
		}
	}
}

// exportClause is the part of an export declaration in front of from.
func exportClause(statement *ast.Node) *ast.Node {
	if !ast.IsExportDeclaration(statement) || statement.AsExportDeclaration().ModuleSpecifier == nil {
		return nil
	}
	return statement.AsExportDeclaration().ExportClause
}

// namespace gives the name of `import * as name`.
func namespace(statement *ast.Node) string {
	if !ast.IsImportDeclaration(statement) || statement.AsImportDeclaration().ImportClause == nil {
		return ""
	}
	bindings := statement.AsImportDeclaration().ImportClause.AsImportClause().NamedBindings
	if bindings == nil || !ast.IsNamespaceImport(bindings) {
		return ""
	}
	return bindings.Name().Text()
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

// couldName says whether a variable or an enum member with this value can stand
// for a name in `x[key]` that the text of the value doesn't tell.
func couldName(value *ast.Node) bool {
	if value == nil {
		return false
	}
	switch value.Kind {
	case ast.KindStringLiteral, ast.KindNoSubstitutionTemplateLiteral, ast.KindNumericLiteral, ast.KindBigIntLiteral, ast.KindTrueKeyword, ast.KindFalseKeyword,
		ast.KindNullKeyword, ast.KindObjectLiteralExpression, ast.KindArrayLiteralExpression, ast.KindArrowFunction, ast.KindFunctionExpression, ast.KindClassExpression:
		return false
	}
	return true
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

// hasClass looks for class expressions, but not in the bodies of functions.
func hasClass(node *ast.Node) bool {
	return node.Kind == ast.KindClassExpression ||
		node.ForEachChild(func(child *ast.Node) bool {
			return (!ast.IsFunctionLike(node) || child != node.Body()) && hasClass(child)
		})
}
