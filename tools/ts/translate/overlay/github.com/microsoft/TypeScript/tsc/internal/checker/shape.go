package checker

import (
	"slices"
	"strings"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/evaluator"
	"github.com/microsoft/TypeScript/tsc/internal/scanner"
	"github.com/zeebo/xxh3"
)

// A shape describes types completely enough to tell whether other files could
// see a difference. A printed type can't do that. For example, both
// `c ? 1 : 2` and a value of type `1 | 2` print as `1 | 2`, but a variable that
// starts with the first one can later be any number.
//
// A shape names classes, interfaces, enums, aliases and namespaces, and the
// caller compares their declarations. It writes out everything else, with all
// that the checker could ask about a member: its flags, and what kind of
// declaration it comes from.
//
// The text doesn't depend on the order in which the checker made the types. So
// a type inside itself is a number of steps outwards. If the text already has a
// type from the same circle, the second time is a number of types back in the text.
// Any other type is a hash of its text. But the order of two declarations counts,
// because the members of a union have the same order.
type shape struct {
	c      *Checker
	file   *ast.SourceFile
	text   []byte
	names  map[string]bool    // of statements in the file that the text relies on
	far    map[*ast.Node]bool // what the text needs outside of the statements in names, if the caller wants that
	within map[*Type]int      // the types around this place, and how deep each one is
	depth  int                // how deep the next one is
	low    int                // the outermost of them that the text mentions
	done   map[*Type]string
	parts  map[*Type]part // those in the text that mention a type around them
	open   []*Type        // the same ones, in the order in which they ended
	count  int            // of the types that the text began since the outermost one
	spots  []int          // where the declarations in the file are that the text met so far
	keyed  map[*Type]keyed
	keys   int
	inside map[*ast.Symbol]int // how many types around this place come from the same declaration
	left   int                 // how many more types to look at, or 0 to give up
	start  uint32              // what the checker had instantiated before
	read   map[*ast.Node]bool  // nodes whose names are in names
}

// A part has the number of a type in the text, and how deep the outermost type
// is that it mentions. It is there until that one ends.
type part struct{ index, low int }

// A keyed type has gone through key: as which one, and with what depth.
type keyed struct{ index, depth int }

// LargestShape limits the types to look at in one file. Giving up is safe, but
// then every edit there counts for all files that use it. deepestShape finds a
// type that leads to another one from the same declaration, and so on forever.
// Objects in objects can also come from one declaration, such as a mapped type.
const (
	LargestShape = 600000
	deepestShape = 30
)

// mostShapeWork limits the types that the checker instantiates for the shapes in
// one file. They can be parts that nothing else needs. The text of a type that is
// inside mostShapeDepth others would be copied that often.
const (
	mostShapeWork  = 200_000
	mostShapeDepth = 300
)

// DescribeTypes gives the shapes of what the checker found for some nodes in a
// file, which are declarations, the class that a class extends, or the type
// behind `typeof x` or `[x]`. It also lists the names in the file that they
// rely on, and where the declarations are that have no name for this. If far
// isn't nil, it lists the statements in other files that the shapes name, and any
// file that they name as a whole. It returns false if there is no good
// description. left says how many more types it may look at.
func (c *Checker) DescribeTypes(nodes []*ast.Node, names map[string]bool, far map[*ast.Node]bool, left *int, start uint32) (text string, spots []int, ok bool) {
	if len(nodes) == 0 {
		return "", nil, true
	}
	s := &shape{c: c, file: ast.GetSourceFileOfNode(nodes[0]), names: names, far: far, within: map[*Type]int{}, done: map[*Type]string{}, parts: map[*Type]part{}, keyed: map[*Type]keyed{},
		inside: map[*ast.Symbol]int{}, left: *left, start: start, read: map[*ast.Node]bool{}}
	defer func() { *left = s.left }()
	limits := watched.limits
	for _, node := range nodes {
		symbol := node.Symbol()
		switch {
		case ast.IsTypeQueryNode(node):
			s.add(c.getTypeFromTypeNode(node))
		case ast.IsComputedPropertyName(node):
			s.add(c.checkComputedPropertyName(node))
		case symbol == nil:
			return "", nil, false
		case ast.IsVariableDeclaration(node) && node.Type() != nil || ast.IsEnumMember(node):
			// The checker takes the name in `x[key]` from the value of key.
			value := c.getTypeOfExpression(node.Initializer())
			if _, ok := tryGetNameFromType(value); ok {
				s.add(value)
			}
		case ast.IsClassLike(node):
			s.add(c.getBaseConstructorTypeOfClass(c.getDeclaredTypeOfSymbol(c.getMergedSymbol(symbol))))
		default:
			symbol = c.getSymbolOfDeclaration(node)
			s.add(c.getTypeOfSymbol(symbol))
			if symbol.Flags()&ast.SymbolFlagsSetAccessor != 0 {
				s.add(c.getWriteTypeOfSymbol(symbol))
			}
			if ast.IsVariableDeclaration(node) && node.Initializer() != nil && c.getTypeOfSymbol(symbol).flags&TypeFlagsESSymbol != 0 {
				// The value can still be a unique symbol, and so a name.
				s.add(c.getTypeOfExpression(node.Initializer()))
			}
		}
		s.print("\n")
		if s.left == 0 || watched.limits > limits {
			return "", nil, false // or something in the text went too deep
		}
	}
	order := slices.Clone(s.spots)
	slices.Sort(order)
	for _, spot := range s.spots {
		s.number(slices.Index(order, spot))
	}
	return string(s.text), s.spots, true
}

func (s *shape) print(text string) { s.text = append(s.text, text...) }

// number writes seven bits in each byte. All but the last one have the eighth.
func (s *shape) number(n int) {
	left := uint(n)
	for ; left > 127; left >>= 7 {
		s.text = append(s.text, byte(left)|128)
	}
	s.text = append(s.text, byte(left))
}

func (s *shape) yes(is bool) {
	if is {
		s.text = append(s.text, '+')
	} else {
		s.text = append(s.text, '-')
	}
}

// quote writes a text that could have any characters.
func (s *shape) quote(text string) {
	s.number(len(text))
	s.print(text)
}

func (s *shape) list(types []*Type) {
	s.print("(")
	for _, t := range types {
		s.add(t)
	}
	s.print(")")
}

// plain leaves out the number that a unique symbol gets, as in "@iterator@23".
func plain(name string) string {
	if end := strings.LastIndexByte(name, '@'); end > 1 && strings.HasPrefix(name, ast.InternalSymbolNamePrefix+"@") {
		return name[:end]
	}
	return name
}

// name writes which declaration a symbol belongs to.
func (s *shape) name(symbol *ast.Symbol) {
	if symbol == nil {
		s.print("?")
		return
	}
	for at := symbol; at != nil; at = at.Parent() {
		s.print(":")
		s.quote(plain(at.Name()))
	}
	s.number(len(symbol.Declarations()))
	if len(symbol.Declarations()) > 0 {
		s.place(symbol.Declarations()[0])
		for _, node := range symbol.Declarations()[1:] {
			s.away(node)
		}
	}
}

// away notes the statement around a declaration in another file, or a file.
func (s *shape) away(node *ast.Node) {
	if file := ast.GetSourceFileOfNode(node); s.far == nil || file == nil || file == s.file && !ast.IsSourceFile(node) {
		return
	}
	for node.Parent != nil && node.Parent.Kind != ast.KindSourceFile {
		node = node.Parent
	}
	s.far[node] = true
}

func inFunction(symbol *ast.Symbol) bool {
	return len(symbol.Declarations()) > 0 &&
		ast.FindAncestor(symbol.Declarations()[0], func(node *ast.Node) bool { return ast.IsFunctionLike(node) || ast.IsClassStaticBlockDeclaration(node) }) != nil
}

// spot tells the first declaration of a symbol from others that the text has
// met. The checker can treat two equal types from one place differently.
func (s *shape) spot(symbol *ast.Symbol) {
	if symbol != nil && len(symbol.Declarations()) > 0 {
		s.at(symbol.Declarations()[0])
	}
}

func (s *shape) at(node *ast.Node) {
	if ast.GetSourceFileOfNode(node) != s.file {
		s.place(node)
		return
	}
	index := slices.Index(s.spots, node.Pos())
	if index < 0 {
		index = len(s.spots)
		s.spots = append(s.spots, node.Pos())
	}
	s.print("@")
	s.number(index)
}

// place writes where a declaration is: the file, the names that the statement
// around it declares, and the way from there. It gives up on one in the same
// file that is inside a function or a static block, because the caller doesn't
// compare that text.
func (s *shape) place(node *ast.Node) {
	file := ast.GetSourceFileOfNode(node)
	if file == nil {
		s.left = 0
		return
	}
	s.away(node)
	if text, ok := placesOf[node]; ok && file != s.file {
		s.print(text)
		return
	}
	before := len(s.text)
	s.way(file, node)
	if file != s.file {
		placesOf[node] = string(s.text[before:])
	}
}

// placesOf remembers what place writes for declarations in other files.
var placesOf = map[*ast.Node]string{}

func (s *shape) way(file *ast.SourceFile, node *ast.Node) {
	s.quote(string(file.PathKey()))
	if ast.IsSourceFile(node) {
		return
	}
	nested := false
	for ; node.Parent.Kind != ast.KindSourceFile; node = node.Parent {
		nested = true
		index, found := 0, false
		node.Parent.ForEachChild(func(child *ast.Node) bool {
			found = child == node
			index++
			return found
		})
		s.number(index)
		s.yes(found)
		if file == s.file && (ast.IsFunctionLike(node.Parent) && node.Parent.Body() == node || ast.IsClassStaticBlockDeclaration(node.Parent)) {
			s.left = 0
		}
	}
	names := DeclaredNames(node)
	if len(names) == 0 {
		if file == s.file {
			s.left = 0
		}
		s.number(slices.Index(file.Statements.Nodes, node))
		return
	}
	// Two namespaces with the same name each have declarations of their own.
	before := 0
	if nested {
		for _, statement := range file.Statements.Nodes {
			if statement == node {
				break
			} else if statement.Kind == node.Kind && slices.Equal(DeclaredNames(statement), names) {
				before++
			}
		}
	}
	s.number(before)
	for _, name := range names {
		s.quote(name)
		if file == s.file {
			s.names[name] = true
		}
	}
}

// DeclaredNames lists the names that a statement declares.
func DeclaredNames(statement *ast.Node) (names []string) {
	switch statement.Kind {
	case ast.KindVariableStatement:
		for _, declaration := range statement.AsVariableStatement().DeclarationList.AsVariableDeclarationList().Declarations.Nodes {
			names = declaredBy(declaration.Name(), names)
		}
	case ast.KindFunctionDeclaration, ast.KindClassDeclaration, ast.KindInterfaceDeclaration, ast.KindTypeAliasDeclaration,
		ast.KindEnumDeclaration, ast.KindModuleDeclaration, ast.KindImportEqualsDeclaration:
		if statement.Name() == nil {
			return []string{"default"}
		}
		names = declaredBy(statement.Name(), names)
	case ast.KindExportAssignment:
		return []string{"default"}
	}
	return names
}

func declaredBy(name *ast.Node, names []string) []string {
	if name == nil {
		return names
	} else if ast.IsBindingPattern(name) {
		for _, element := range name.Elements() {
			names = declaredBy(element.Name(), names)
		}
		return names
	}
	return append(names, name.Text())
}

// special numbers the types that look like another type but behave in another
// way.
func (s *shape) special(t *Type) {
	c := s.c
	for i, one := range []*Type{c.autoType, c.wildcardType, c.blockedStringType, c.nonInferrableAnyType, c.intrinsicMarkerType, c.undefinedWideningType,
		c.missingType, c.optionalType, c.nullWideningType, c.silentNeverType, c.implicitNeverType, c.unreachableNeverType, c.uniqueLiteralType,
		c.emptyObjectType, c.emptyJsxObjectType, c.emptyFreshJsxObjectType, c.emptyTypeLiteralType, c.unknownEmptyObjectType, c.emptyGenericType,
		c.anyFunctionType, c.noConstraintType, c.circularConstraintType, c.resolvingDefaultType, c.autoArrayType} {
		if t == one {
			s.print("#")
			s.number(i)
			return
		}
	}
}

func (s *shape) add(t *Type) {
	c := s.c
	if t == nil || s.left == 0 {
		s.print("-")
		return
	}
	s.left--
	local := t.alias != nil && inFunction(t.alias.symbol)
	if local {
		// This alias can use type parameters of the function, and the caller
		// doesn't compare it. But its name can be in an error.
		s.print("A")
		s.quote(t.alias.symbol.Name())
		s.spot(t.alias.symbol)
		if len(t.alias.typeArguments) > 0 {
			s.name(t.alias.symbol)
			s.list(t.alias.typeArguments)
		}
	}
	if text, ok := s.done[t]; ok {
		s.print(text)
		return
	} else if depth, ok := s.within[t]; ok {
		s.print("^")
		s.number(s.depth - depth)
		s.low = min(s.low, depth)
		return
	} else if part, ok := s.parts[t]; ok {
		s.print("~")
		s.number(s.count - part.index)
		s.low = min(s.low, part.low)
		return
	}
	switch {
	case c.isErrorType(t) || t == c.unresolvedType:
		s.print("E")
	case t.flags&TypeFlagsIntrinsic != 0:
		s.print(t.AsIntrinsicType().intrinsicName)
		s.print(" ")
		s.special(t)
	case t.alias != nil && !local:
		s.print("A")
		s.name(t.alias.symbol)
		s.list(t.alias.typeArguments)
		s.fresh(t)
	case t.flags&TypeFlagsEnumLike != 0 && t.symbol != nil:
		s.print("N")
		s.name(t.symbol)
		s.fresh(t)
	case t.flags&TypeFlagsLiteral != 0:
		s.print("L")
		s.number(int(t.flags & TypeFlagsLiteral))
		s.quote(evaluator.AnyToString(t.AsLiteralType().value))
		s.fresh(t)
	case t.flags&TypeFlagsUniqueESSymbol != 0:
		s.print("Q")
		s.name(t.symbol)
	default:
		s.whole(t)
	}
}

// whole writes a hash of a type that has other types in it, or its text if that
// mentions a type around it.
func (s *shape) whole(t *Type) {
	if s.c.instantiationCount = 0; s.c.TotalInstantiationCount-s.start > mostShapeWork || s.depth > mostShapeDepth {
		s.left = 0
	}
	text, low, depth, index, open := s.text, s.low, s.depth, s.count, len(s.open)
	s.text, s.low = nil, depth
	s.within[t] = depth
	s.depth++
	s.count++
	switch {
	case t.flags&TypeFlagsUnion != 0:
		s.print("U")
		s.number(int(t.objectFlags & ObjectFlagsPropagatingFlags))
		s.list(t.Types())
		if origin := t.AsUnionType().origin; origin != nil {
			s.number(int(origin.flags))
			if origin.flags&TypeFlagsUnionOrIntersection != 0 {
				s.list(origin.Types())
			} else {
				s.add(origin)
			}
		}
	case t.flags&TypeFlagsIntersection != 0:
		s.print("I")
		s.number(int(t.objectFlags & ObjectFlagsPropagatingFlags))
		s.list(t.Types())
	case t.flags&TypeFlagsTypeParameter != 0:
		s.parameter(t)
	case t.flags&TypeFlagsObject != 0:
		s.object(t)
	case t.flags&TypeFlagsIndex != 0:
		s.print("K")
		s.add(t.AsIndexType().target)
	case t.flags&TypeFlagsIndexedAccess != 0:
		s.print("X")
		s.number(int(t.AsIndexedAccessType().accessFlags))
		s.add(t.AsIndexedAccessType().objectType)
		s.add(t.AsIndexedAccessType().indexType)
	case t.flags&TypeFlagsTemplateLiteral != 0:
		s.print("`")
		for _, text := range t.AsTemplateLiteralType().texts {
			s.quote(text)
		}
		s.list(t.AsTemplateLiteralType().types)
	case t.flags&TypeFlagsStringMapping != 0:
		s.print("M")
		s.name(t.symbol)
		s.add(t.AsStringMappingType().target)
	case t.flags&TypeFlagsSubstitution != 0:
		s.print("S")
		s.add(t.AsSubstitutionType().baseType)
		s.add(t.AsSubstitutionType().constraint)
	case t.flags&TypeFlagsConditional != 0:
		of := t.AsConditionalType()
		s.print("C")
		s.source(of.root.node.AsNode())
		s.add(of.checkType)
		s.add(of.extendsType)
		s.mapped(of.root.outerTypeParameters, of.mapper)
	default:
		s.left = 0
	}
	delete(s.within, t)
	s.depth--
	if s.low < depth {
		// Something inside can mention this type, and so all that it mentions.
		for _, inside := range s.open[open:] {
			s.parts[inside] = part{s.parts[inside].index, s.low}
		}
		s.parts[t] = part{index, s.low}
		s.open = append(s.open, t)
		s.text = append(text, s.text...)
		s.low = min(s.low, low)
		return
	}
	// The hash stands for all of the parts in it.
	s.end(open, 0)
	s.count = index
	sum := xxh3.Hash128(s.text).Bytes()
	one := "{" + string(sum[:])
	s.done[t] = one
	s.text, s.low = append(text, one...), low
}

// end forgets the last parts, from one on, that mention nothing further out than
// some depth.
func (s *shape) end(from, depth int) {
	kept := s.open[:from]
	for _, t := range s.open[from:] {
		if s.parts[t].low < depth {
			kept = append(kept, t)
		} else {
			delete(s.parts, t)
		}
	}
	s.open = kept
}

// source writes the text of a node, which could be anywhere.
func (s *shape) source(node *ast.Node) {
	s.place(node)
	text, ok := sourcesOf[node]
	if !ok {
		if text = scanner.GetTextOfNode(node); len(text) > 32 {
			sum := xxh3.HashString128(text).Bytes()
			text = "{" + string(sum[:])
		}
		sourcesOf[node] = text
	}
	s.quote(text)
	if ast.GetSourceFileOfNode(node) == s.file && !s.read[node] {
		s.read[node] = true
		s.mentions(node)
	}
}

// sourcesOf remembers what source writes for a node.
var sourcesOf = map[*ast.Node]string{}

func (s *shape) mentions(node *ast.Node) bool {
	if ast.IsIdentifier(node) {
		s.names[node.Text()] = true
	}
	return node.ForEachChild(s.mentions)
}

// mapped writes what the outer type parameters of a node stand for.
func (s *shape) mapped(parameters []*Type, mapper *TypeMapper) {
	for _, p := range parameters {
		if mapper != nil {
			s.add(mapper.Map(p))
		}
	}
}

// fresh counts the literals that widen, as 1 does in `let x = 1`.
func (s *shape) fresh(t *Type) {
	count, all := 0, []*Type{t}
	if t.flags&TypeFlagsUnion != 0 {
		all = t.Types()
	}
	for _, one := range all {
		if one.flags&TypeFlagsFreshable != 0 && isFreshLiteralType(one) {
			count++
		}
	}
	s.number(count)
}

func (s *shape) parameter(t *Type) {
	s.print("T")
	s.name(t.symbol)
	s.about(t)
}

func (s *shape) about(t *Type) {
	s.yes(t.AsTypeParameter().isThisType)
	if t.AsTypeParameter().isThisType || t.symbol == nil {
		return
	}
	for _, node := range t.symbol.Declarations() {
		if ast.IsTypeParameterDeclaration(node) {
			s.number(int(node.ModifierFlags()))
		}
	}
	s.add(s.c.getConstraintOfTypeParameter(t))
	s.add(s.c.getDefaultFromTypeParameter(t))
}

const namedKinds = ast.SymbolFlagsClass | ast.SymbolFlagsInterface | ast.SymbolFlagsEnum | ast.SymbolFlagsModule

// named says whether a type is all that its symbol stands for, such as a class
// or `typeof x` for a namespace x. An import can make another type from a
// namespace. The declarations of a function don't show its result.
func (s *shape) named(t *Type) bool {
	if t.symbol == nil || t.symbol.Flags()&namedKinds == 0 || t.objectFlags&(ObjectFlagsInstantiated|ObjectFlagsIsClassInstanceClone) != 0 {
		return false
	} else if t.objectFlags&ObjectFlagsClassOrInterface != 0 {
		return true
	} else if t.symbol.Flags()&ast.SymbolFlagsFunction != 0 {
		return false
	} else if len(t.symbol.Declarations()) == 0 {
		return t == s.c.getTypeOfSymbol(t.symbol)
	}
	return s.c.getSymbolOfDeclaration(t.symbol.Declarations()[0]) == t.symbol && t == s.c.getTypeOfSymbol(t.symbol)
}

// key writes what CompareTypes looks at. It puts the members of a union in order,
// and can go through types that nothing else in the description has. depth limits
// types that lead to larger ones of the same kind without end.
func (s *shape) key(t *Type, depth int) {
	if t == nil || depth == 0 || s.left == 0 {
		s.print("-")
		return
	} else if before, ok := s.keyed[t]; ok && before.depth >= depth {
		s.print("=")
		s.number(before.index)
		return
	}
	s.keys++
	s.keyed[t] = keyed{s.keys, depth}
	s.left--
	list := func(types []*Type) {
		s.number(len(types))
		for _, one := range types {
			s.key(one, depth-1)
		}
	}
	s.number(getSortOrderFlags(t))
	if symbol := getTypeNameSymbol(t); symbol != nil {
		s.quote(symbol.Name())
		s.spot(symbol)
		list(t.alias.TypeArguments())
	}
	switch {
	case t.flags&TypeFlagsObject != 0:
		s.spot(t.symbol)
		if t.objectFlags&ObjectFlagsReference == 0 || t.AsTypeReference().node != nil {
			s.behind(t, depth)
		} else {
			list(s.c.getTypeArguments(t))
		}
	case t.flags&TypeFlagsUnion != 0 && t.AsUnionType().origin != nil:
		s.key(t.AsUnionType().origin, depth-1)
	case t.flags&TypeFlagsUnionOrIntersection != 0:
		list(t.Types())
	case t.flags&(TypeFlagsEnumLike|TypeFlagsUniqueESSymbol|TypeFlagsTypeParameter) != 0:
		s.spot(t.symbol)
	case t.flags&TypeFlagsLiteral != 0:
		s.quote(evaluator.AnyToString(t.AsLiteralType().value))
	case t.flags&TypeFlagsIndex != 0:
		s.key(t.AsIndexType().target, depth-1)
	case t.flags&TypeFlagsIndexedAccess != 0:
		s.key(t.AsIndexedAccessType().objectType, depth-1)
		s.key(t.AsIndexedAccessType().indexType, depth-1)
	case t.flags&TypeFlagsConditional != 0:
		s.at(t.AsConditionalType().root.node.AsNode())
		s.mapper(t.AsConditionalType().mapper, depth)
	case t.flags&TypeFlagsSubstitution != 0:
		s.key(t.AsSubstitutionType().baseType, depth-1)
		s.key(t.AsSubstitutionType().constraint, depth-1)
	case t.flags&TypeFlagsTemplateLiteral != 0:
		for _, text := range t.AsTemplateLiteralType().texts {
			s.quote(text)
		}
		list(t.AsTemplateLiteralType().types)
	case t.flags&TypeFlagsStringMapping != 0:
		s.key(t.AsStringMappingType().target, depth-1)
	}
}

// behind writes the parts of key for an object type that come from its type
// arguments. Two calls of one function can give types that differ only there.
func (s *shape) behind(t *Type, depth int) {
	m := t.AsObjectType().mapper
	switch {
	case t.objectFlags&ObjectFlagsReference != 0:
		s.at(t.AsTypeReference().node)
	case t.objectFlags&ObjectFlagsInstantiationExpressionType != 0:
		s.at(t.AsInstantiationExpressionType().node)
	case t.objectFlags&ObjectFlagsReverseMapped != 0:
		s.key(t.AsReverseMappedType().source, depth-1)
		s.key(t.AsReverseMappedType().mappedType, depth-1)
		s.key(t.AsReverseMappedType().constraintType, depth-1)
	case t.objectFlags&ObjectFlagsMapped != 0 && m != nil && m.Kind() == TypeMapperKindComposite:
		m = castTypeMapper[CompositeTypeMapper](m, TypeMapperKindComposite).m2
	}
	s.mapper(m, depth)
}

func (s *shape) mapper(m *TypeMapper, depth int) {
	if m == nil {
		return
	}
	list := func(types []*Type) {
		s.number(len(types))
		for _, t := range types {
			s.key(t, depth-1)
		}
	}
	switch kind := comparableMapperKind(m.Kind()); kind {
	case TypeMapperKindSimple:
		one := castTypeMapper[SimpleTypeMapper](m, kind)
		list([]*Type{one.source, one.target})
	case TypeMapperKindArray:
		many := castTypeMapper[ArrayTypeMapper](m, kind)
		list(many.sources)
		list(many.targets)
	case TypeMapperKindMerged:
		both := castTypeMapper[MergedTypeMapper](m, kind)
		s.mapper(both.m1, depth)
		s.mapper(both.m2, depth)
	}
}

// deepest is how many type arguments inside each other key follows.
const deepest = 6

func (s *shape) object(t *Type) {
	c, flags := s.c, t.objectFlags
	if flags&ObjectFlagsReference != 0 {
		target := t.Target()
		s.print("D")
		if target.objectFlags&ObjectFlagsTuple != 0 {
			tuple := target.AsTupleType()
			s.yes(tuple.readonly)
			for _, info := range tuple.elementInfos {
				s.number(int(info.flags))
				if info.labeledDeclaration != nil && info.labeledDeclaration.Name() != nil {
					s.quote(scanner.GetTextOfNode(info.labeledDeclaration.Name()))
				}
			}
		} else {
			s.name(target.symbol)
		}
		s.number(int(flags & ObjectFlagsPropagatingFlags))
		s.list(c.getTypeArguments(t))
		if t.AsTypeReference().node != nil {
			s.behind(t, deepest)
		}
		return
	}
	s.number(int(flags & (ObjectFlagsObjectTypeKindMask | ObjectFlagsObjectLiteral | ObjectFlagsObjectLiteralPatternWithComputedProperties | ObjectFlagsJsxAttributes |
		ObjectFlagsJSLiteral | ObjectFlagsFreshLiteral | ObjectFlagsArrayLiteral | ObjectFlagsPropagatingFlags | ObjectFlagsContainsSpread | ObjectFlagsObjectRestType |
		ObjectFlagsIsClassInstanceClone)))
	if t.symbol == nil || len(t.symbol.Declarations()) == 0 {
		s.special(t)
	} else if t.symbol.Flags()&namedKinds == 0 {
		s.spot(t.symbol)
	}
	if !s.named(t) {
		s.behind(t, deepest)
		if t.symbol != nil {
			if s.inside[t.symbol]++; s.inside[t.symbol] > deepestShape {
				s.left = 0
			}
			defer func() { s.inside[t.symbol]-- }()
		}
	}
	if t.symbol != nil {
		s.number(int(t.symbol.Flags() & (namedKinds | ast.SymbolFlagsFunction | ast.SymbolFlagsMethod | ast.SymbolFlagsObjectLiteral | ast.SymbolFlagsTypeLiteral)))
		if at := t.symbol.ValueDeclaration(); at != nil && ast.IsExpression(at) {
			s.yes(c.isContextSensitive(at))
		}
		if t.symbol.Flags()&namedKinds != 0 {
			s.name(t.symbol)
			if s.named(t) {
				return
			}
		}
	}
	if flags&ObjectFlagsMapped != 0 {
		s.source(t.AsMappedType().declaration.AsNode())
		s.add(c.getConstraintTypeFromMappedType(t))
		if c.isGenericMappedType(t) {
			s.add(c.getTypeParameterFromMappedType(t))
			s.add(c.getTemplateTypeFromMappedType(t))
			s.add(c.getNameTypeFromMappedType(t))
			return
		}
	}
	for _, p := range c.getPropertiesOfType(t) {
		s.member(p)
	}
	for _, kind := range []SignatureKind{SignatureKindCall, SignatureKindConstruct} {
		for _, signature := range c.getSignaturesOfType(t, kind) {
			s.print("\n!")
			s.number(int(kind))
			s.signature(signature)
		}
	}
	for _, info := range c.getIndexInfosOfType(t) {
		s.print("\n[")
		s.yes(info.isReadonly)
		s.add(info.keyType)
		s.add(info.valueType)
		s.number(len(info.components))
	}
}

const memberChecks = ast.CheckFlagsSynthetic | ast.CheckFlagsReadonly | ast.CheckFlagsPartial | ast.CheckFlagsNonUniformAndLiteral | ast.CheckFlagsContainsPublic |
	ast.CheckFlagsContainsProtected | ast.CheckFlagsContainsPrivate | ast.CheckFlagsContainsWritePublic | ast.CheckFlagsContainsWriteProtected |
	ast.CheckFlagsContainsWritePrivate | ast.CheckFlagsContainsStatic | ast.CheckFlagsLate | ast.CheckFlagsReverseMapped | ast.CheckFlagsOptionalParameter |
	ast.CheckFlagsRestParameter | ast.CheckFlagsHasNeverType | ast.CheckFlagsMapped | ast.CheckFlagsStripOptional

// member writes a property or a parameter.
func (s *shape) member(p *ast.Symbol) {
	c := s.c
	s.print("\n.")
	s.quote(plain(p.Name()))
	s.add(c.valueSymbolLinks.Get(p).getNameType())
	s.number(int(p.Flags() & (ast.SymbolFlagsValue | ast.SymbolFlagsOptional | ast.SymbolFlagsPrototype | ast.SymbolFlagsAssignment | ast.SymbolFlagsReplaceableByMethod)))
	s.number(int(p.CheckFlags() & memberChecks))
	s.number(int(getDeclarationModifierFlagsFromSymbol(p)))
	s.yes(c.isReadonlySymbol(p))
	s.origin(p)
	for from := p; from.CheckFlags()&ast.CheckFlagsMapped != 0 && c.mappedSymbolLinks.Has(from); {
		if from = c.mappedSymbolLinks.Get(from).syntheticOrigin; from == nil {
			break
		}
		s.print("<")
		s.number(int(from.Flags() & ast.SymbolFlagsValue))
		s.origin(from)
	}
	t := c.getTypeOfSymbol(p)
	s.add(t)
	if p.Flags()&(ast.SymbolFlagsProperty|ast.SymbolFlagsAccessor) != 0 {
		if other := c.getWriteTypeOfSymbol(p); other != t {
			s.print("=")
			s.add(other)
		}
	}
}

// origin writes what kind of declarations a symbol comes from. The checker
// treats a field in a class differently from one in an interface, for example,
// and a call ends the flow only through names with a type of their own.
func (s *shape) origin(p *ast.Symbol) {
	if p.Flags()&ast.SymbolFlagsAlias != 0 {
		// The spread of a namespace has the exports themselves.
		if to := s.c.resolveSymbol(p); to != p {
			s.print(">")
			for _, node := range slices.Concat(p.Declarations(), to.Declarations()) {
				s.away(node)
			}
			s.origin(to)
		}
	}
	s.yes(p.ValueDeclaration() != nil)
	s.number(len(p.Declarations()))
	for _, node := range p.Declarations() {
		s.number(int(node.Kind))
		s.number(int(node.ModifierFlags()))
		s.yes(node.Type() != nil)
		s.yes(s.c.isDeclarationWithExplicitTypeAnnotation(node))
		s.yes(ast.HasQuestionToken(node))
		if name := ast.GetNameOfDeclaration(node); name != nil {
			s.number(int(name.Kind)) // 0 and "0" are different keys
		}
		if ast.IsParameterDeclaration(node) || ast.IsPropertyDeclaration(node) || ast.IsBindingElement(node) {
			s.yes(node.Initializer() != nil)
		}
		if node.Parent != nil {
			s.number(int(node.Parent.Kind))
		}
	}
	if of := p.Parent(); of != nil && of.Flags()&(ast.SymbolFlagsClass|ast.SymbolFlagsInterface) != 0 {
		s.name(of)
	}
}

func (s *shape) signature(signature *Signature) {
	c := s.c
	s.number(int(signature.flags & (SignatureFlagsPropagatingFlags | SignatureFlagsIsNonInferrable)))
	s.number(c.getMinArgumentCount(signature))
	s.yes(c.hasTypePredicateOrNeverReturnType(signature))
	if at := signature.declaration; at != nil {
		s.number(int(at.Kind))
		s.number(int(at.ModifierFlags()))
		s.yes(ast.IsFunctionLike(at) && at.Type() != nil)
		if ast.IsConstructorDeclaration(at) {
			s.name(c.getSymbolOfDeclaration(at.Parent))
		}
	}
	var inside []*Type
	depth, open := s.depth, len(s.open)
	if extra := signature.extra; extra != nil {
		// These can mention each other, so all of them come first.
		for _, t := range extra.typeParameters {
			if _, ok := s.within[t]; !ok {
				s.within[t] = s.depth
				s.depth++
				inside = append(inside, t)
			}
		}
		for _, t := range extra.typeParameters {
			if t.symbol != nil {
				s.quote(t.symbol.Name())
			}
			s.about(t)
		}
		if extra.thisParameter != nil {
			s.print("\nthis")
			s.add(c.getTypeOfSymbol(extra.thisParameter))
		}
	}
	for _, p := range signature.parameters {
		s.member(p)
	}
	s.print("=>")
	s.add(c.getReturnTypeOfSignature(signature))
	if is := c.getTypePredicateOfSignature(signature); is != nil {
		s.print("is")
		s.number(int(is.kind))
		s.number(int(is.parameterIndex))
		s.quote(is.parameterName)
		s.add(is.t)
	}
	for _, t := range inside {
		delete(s.within, t)
	}
	if s.depth = depth; len(inside) > 0 {
		s.end(open, depth)
	}
}
