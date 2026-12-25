package checker

import (
	"slices"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/diagnostics"
	"github.com/microsoft/TypeScript/tsc/internal/evaluator"
	"github.com/microsoft/TypeScript/tsc/internal/jsnum"
)

// What a checker prints about a file almost never depends on the files that it
// checked before. There are some exceptions. When types or values need each other
// in a circle, the one that the checker reaches first decides what the others
// see. A type that goes too deep is only reported where that first happens. And a
// checker may find an error in another file, which counts only if that file is
// also its own to check. So the program watches for all of these.
//
// Some of them hardly ever change an error. For those the program looks closer
// before it gives up. See FileInDoubt and VariancesHold.
var watched struct {
	file      *ast.SourceFile
	checked   map[*ast.SourceFile]int
	matters   bool
	elsewhere []*ast.Diagnostic

	done  map[*ast.SourceFile]bool // files that this copy has checked
	early map[*ast.SourceFile]bool // files with an error that was found before that
	doubt bool                     // about the file that is being checked

	enums     []*ast.Node    // whose values are being worked out, and so on
	inOrder   []*ast.Node    // the first enum of each such stack
	mixed     bool           // whether enums needed each other
	variances []*ast.Symbol  // generic types
	from      int            // how many other things were, before the first of these
	circles   []*ast.Symbol  // generic types that needed each other's variance
	indexes   []*Type        // interfaces whose index signatures are being worked out
	below     int            // levels of constraints under the one that is
	levels    map[*Type]int  // how many each type has, if there are more than two
	deep      []*Type        // those with more than mostLevels
	now       map[*Type]bool // what ConstraintsHold has worked out since its last start
	before    map[*Type]*Type
	starts    []*ast.Symbol // the first type of each such stack
	asked     []*ast.Symbol // all types whose variance was needed outside of a stack

	reads  []*ast.Node          // private members that other files read
	unused []*ast.Node          // private members that their own file does not use
	away   map[*ast.Symbol]bool // private members that only other files have read so far
}

// deepTypes is half the depth at which Go gives up on a type. A type can start
// anywhere inside another one, so in another order it could get twice as deep.
const deepTypes = 50

// manyTypes is half the number of types at which Go gives up on a statement.
const manyTypes = 2_500_000

// WatchErrors says which file is about to be checked. The map holds all of the
// files that some copy of the program checks. Without a map, nothing is watched.
func (c *Checker) WatchErrors(file *ast.SourceFile, checked map[*ast.SourceFile]int) {
	watched.file, watched.checked = file, checked
	if watched.done == nil {
		watched.done, watched.early, watched.away = map[*ast.SourceFile]bool{}, map[*ast.SourceFile]bool{}, map[*ast.Symbol]bool{}
	}
	watched.done[file], watched.doubt = true, false
	c.instantiationStack = make([]*Type, 0, deepTypes)
	c.freeRelater = nil
}

// getRelater makes room for half of the depth at which a comparison gives up.
func (c *Checker) getRelater() *Relater {
	r := c.freeRelater
	if r == nil {
		r = &Relater{c: c, sourceStack: make([]*Type, 0, deepTypes), targetStack: make([]*Type, 0, deepTypes)}
	}
	c.freeRelater = r.next
	return r
}

func noteOrder() {
	if watched.checked != nil {
		watched.matters = true
	}
}

// OrderMatters tells whether there was a circle, a type that went too deep or an
// error about no file. With other files in this copy, or in another order, the
// errors could then be different.
func OrderMatters() bool { return watched.matters }

// FileInDoubt says whether the errors of the file that was just checked could be
// different if this checker had checked no other file. It is worth finding out.
func (c *Checker) FileInDoubt() bool {
	if watched.doubt || watched.early[watched.file] {
		return true
	}
	// A stack was moved if it got deeper than the room that it had.
	for r := c.freeRelater; r != nil; r = r.next {
		if cap(r.sourceStack) != deepTypes || cap(r.targetStack) != deepTypes {
			return true
		}
	}
	return cap(c.instantiationStack) != deepTypes
}

// FoundElsewhere has the errors in files that some copy checks, but which were
// not being checked here at the time. The copy that checks such a file has to
// find the same error by itself.
func FoundElsewhere() []*ast.Diagnostic { return watched.elsewhere }

// FoundIn has the errors that this checker knows in a file so far, including
// those that a comment in the file hides.
func (c *Checker) FoundIn(file *ast.SourceFile) []*ast.Diagnostic {
	return c.diagnostics.GetDiagnosticsForFile(file)
}

func (c *Checker) addDiagnostic(diagnostic *ast.Diagnostic) *ast.Diagnostic {
	// Discard diagnostics created while at the maximum number of recursive TypeToString invocations.
	if c.serializationLevel < maxSerializationLevel {
		if in := diagnostic.File(); watched.checked != nil {
			if in == nil || circularOrTooDeep(diagnostic.Code()) {
				noteOrder()
			} else if in != watched.file {
				if _, ok := watched.checked[in]; ok {
					watched.elsewhere = append(watched.elsewhere, diagnostic)
					if !watched.done[in] {
						watched.early[in] = true
					}
				}
			}
		}
		return c.diagnostics.Add(diagnostic)
	}
	return diagnostic
}

func circularOrTooDeep(code int32) bool {
	switch code {
	case 1062, 2303, 2310, 2313, 2321, 2456, 2502, 2506, 2563, 2577, 2589, 2590, 2615, 2716, 2859, 4109, 4110, 5114, 5115, 7022, 7023, 7024:
		return true
	}
	return false
}

// The functions below are Go's own, apart from watching.

// A circle of one is always entered at the same place.
func (c *Checker) pushTypeResolution(target TypeSystemEntity, propertyName TypeSystemPropertyName) bool {
	resolutionCycleStartIndex := c.findResolutionCycleStartIndex(target, propertyName)
	if resolutionCycleStartIndex >= 0 {
		if len(c.typeResolutions)-resolutionCycleStartIndex > 1 {
			noteOrder()
		}
		// A cycle was found
		for i := resolutionCycleStartIndex; i < len(c.typeResolutions); i++ {
			c.typeResolutions[i].result = false
		}
		return false
	}
	// Go starts over while it picks an overload or works out a variance. It does
	// not see a circle that goes back to something from before that.
	for i := c.resolutionStart - 1; i >= 0; i-- {
		resolution := &c.typeResolutions[i]
		if c.typeResolutionHasProperty(resolution) {
			break
		}
		if resolution.target == target && resolution.propertyName == propertyName {
			if len(watched.variances) > 0 && i < watched.from {
				noteCircle(watched.variances)
			} else if i < len(c.typeResolutions)-1 && !onlyHere(c.typeResolutions[i:]) {
				noteOrder()
			}
			break
		}
	}
	c.typeResolutions = append(c.typeResolutions, TypeResolution{target: target, propertyName: propertyName, result: true})
	return true
}

// onlyHere says whether nothing but the file that is being checked can lead to a
// circle, so that no other file can enter it at another place.
func onlyHere(circle []TypeResolution) bool {
	for _, resolution := range circle {
		var at *ast.Node
		switch target := resolution.target.(type) {
		case *ast.Symbol:
			if len(target.Declarations()) == 1 {
				at = target.Declarations()[0]
			}
		case *Signature:
			at = target.declaration
		}
		if at == nil || ast.GetSourceFileOfNode(at) != watched.file {
			return false
		}
	}
	return NobodyImports(watched.file)
}

// NobodyImports says whether no file of the program can see this one.
var NobodyImports func(*ast.SourceFile) bool

func (c *Checker) checkSourceElement(node *ast.Node) bool {
	if node != nil {
		saveCurrentNode := c.currentNode
		saveWithinUnreachableCode := c.withinUnreachableCode
		c.currentNode = node
		c.instantiationCount = 0
		c.checkSourceElementWorker(node)
		if c.instantiationCount > manyTypes {
			watched.doubt = true
		}
		c.currentNode = saveCurrentNode
		c.withinUnreachableCode = saveWithinUnreachableCode
	}
	return false
}

func (c *Checker) resolveDeclaredMembers(t *Type) *InterfaceType {
	d := t.AsInterfaceType()
	if !d.declaredMembersResolved {
		members := c.getMembersOfSymbol(t.symbol)
		d.declaredMembersResolved = true
		d.declaredMembers = members
		d.declaredCallSignatures = c.getSignaturesOfSymbol(d.declaredMembers[ast.InternalSymbolNameCall])
		d.declaredConstructSignatures = c.getSignaturesOfSymbol(d.declaredMembers[ast.InternalSymbolNameNew])
		watched.indexes = append(watched.indexes, t)
		d.declaredIndexInfos = c.getIndexInfosOfSymbol(t.symbol)
		watched.indexes = watched.indexes[:len(watched.indexes)-1]
	} else if n := len(watched.indexes); n > 1 && slices.Contains(watched.indexes[:n-1], t) {
		// The other interface sees this one without its index signatures.
		noteOrder()
	}
	return d
}

func (c *Checker) getResolvedBaseConstraint(t *Type, stack []RecursionId) *Type {
	constrained := t.AsConstrainedType()
	if constrained == nil {
		return t
	}
	if len(stack) == 0 && watched.now == nil {
		t.objectFlags |= objectFlagsAsked
	}
	if watched.now != nil && !watched.now[t] {
		watched.now[t] = true
		if _, known := watched.before[t]; !known {
			watched.before[t] = constrained.resolvedBaseConstraint
		}
		constrained.resolvedBaseConstraint = nil
	}
	if constrained.resolvedBaseConstraint != nil {
		if len(stack) > 0 {
			watched.below = max(watched.below, watched.levels[t], 2)
		}
		return constrained.resolvedBaseConstraint
	}
	if !c.pushTypeResolution(t, TypeSystemPropertyNameResolvedBaseConstraint) {
		return c.circularConstraintType
	}
	var constraint *Type
	// We always explore at least 10 levels of nested constraints. Thereafter, we continue to explore
	// up to 50 levels of nested constraints provided there are no "deeply nested" types on the stack
	// (i.e. no types for which five instantiations have been recorded on the stack). If we reach 50
	// levels of nesting, we are presumably exploring a repeating pattern with a long cycle that hasn't
	// yet triggered the deeply nested limiter. We have no test cases that actually get to 50 levels of
	// nesting, so it is effectively just a safety stop.
	identity := getRecursionIdentity(t)
	outside := watched.below
	watched.below = 0
	if len(stack) < mostLevels || len(stack) < 50 && !slices.Contains(stack, identity) {
		constraint = c.computeBaseConstraint(c.getSimplifiedType(t /*writing*/, false), append(stack, identity))
	} else {
		watched.below = 1000 // or any other number, because Go gives up here
	}
	levels := watched.below + 1
	watched.below = outside
	if len(stack) > 0 {
		watched.below = max(outside, levels)
	}
	if watched.checked != nil && levels > 2 && watched.now == nil {
		if watched.levels == nil {
			watched.levels = map[*Type]int{}
		}
		watched.levels[t] = levels
		if levels > mostLevels {
			watched.deep = append(watched.deep, t)
		}
	}
	if !c.popTypeResolution() {
		if t.flags&TypeFlagsTypeParameter != 0 {
			errorNode := c.getConstraintDeclaration(t)
			if errorNode != nil {
				diagnostic := c.error(errorNode, diagnostics.Type_parameter_0_has_a_circular_constraint, c.TypeToString(t))
				if c.currentNode != nil && !isNodeDescendantOf(errorNode, c.currentNode) && !isNodeDescendantOf(c.currentNode, errorNode) {
					diagnostic.AddRelatedInfo(NewDiagnosticForNode(c.currentNode, diagnostics.Circularity_originates_in_type_at_this_location))
				}
			}
		}
		constraint = c.circularConstraintType
	}
	if constraint == nil {
		constraint = c.noConstraintType
	}
	if constrained.resolvedBaseConstraint == nil {
		constrained.resolvedBaseConstraint = constraint
	}
	return constraint
}

// objectFlagsAsked marks a type whose constraint something needed, and not only
// the constraint of another type. TypeScript doesn't use this bit.
const objectFlagsAsked ObjectFlags = 1 << 31

// mostLevels is how many levels of constraints Go always explores.
const mostLevels = 10

// mostDeep is the largest number of types that ConstraintsHold tries.
const mostDeep = 500

// ConstraintsHold says whether the constraints that something needed are the
// same if a checker starts somewhere else. Go can give up on a type with many
// levels, and then all types on the way there have no constraint. But that
// doesn't happen if it knew some of them before. So this starts again from each
// type with enough levels. This checker does no more work after that.
//
// It only does this for types that name a type parameter of a checked file. In
// the declarations of some libraries, constraints do depend on the start, and
// that hardly ever changes an error.
func (c *Checker) ConstraintsHold() bool {
	watched.before = map[*Type]*Type{}
	defer func() { watched.now = nil }()
	tried := 0
	for _, start := range watched.deep {
		if start.checker != c || start.objectFlags&objectFlagsAsked == 0 || !c.namesChecked(start, 0) {
			continue
		}
		if tried++; tried > mostDeep {
			return false
		}
		watched.now = map[*Type]bool{}
		c.getResolvedBaseConstraint(start, nil)
		for t := range watched.now {
			before := watched.before[t]
			if before != nil && before != t.AsConstrainedType().resolvedBaseConstraint && t.objectFlags&objectFlagsAsked != 0 {
				return false
			}
		}
	}
	return true
}

// namesChecked says whether a type names a type parameter of a checked file.
func (c *Checker) namesChecked(t *Type, depth int) bool {
	named := func(types ...*Type) bool {
		return slices.ContainsFunc(types, func(t *Type) bool { return c.namesChecked(t, depth+1) })
	}
	switch {
	case t == nil || depth > 5:
		return false
	case t.flags&TypeFlagsTypeParameter != 0:
		if t.symbol == nil || len(t.symbol.Declarations()) == 0 {
			return false
		}
		_, checked := watched.checked[ast.GetSourceFileOfNode(t.symbol.Declarations()[0])]
		return checked
	case t.alias != nil && named(t.alias.typeArguments...):
		return true
	case t.flags&TypeFlagsUnionOrIntersection != 0:
		return named(t.Types()...)
	case t.flags&TypeFlagsIndex != 0:
		return named(t.AsIndexType().target)
	case t.flags&TypeFlagsIndexedAccess != 0:
		return named(t.AsIndexedAccessType().objectType, t.AsIndexedAccessType().indexType)
	case t.flags&TypeFlagsTemplateLiteral != 0:
		return named(t.AsTemplateLiteralType().types...)
	case t.flags&TypeFlagsStringMapping != 0:
		return named(t.AsStringMappingType().target)
	case t.flags&TypeFlagsConditional != 0:
		of := t.AsConditionalType()
		if named(of.checkType, of.extendsType) {
			return true
		}
		return of.mapper != nil && slices.ContainsFunc(of.root.outerTypeParameters, func(p *Type) bool { return named(of.mapper.Map(p)) })
	case t.objectFlags&ObjectFlagsReference != 0:
		return named(c.getTypeArguments(t)...)
	}
	return false
}

func (c *Checker) getEnumMemberValue(node *ast.Node) evaluator.Result {
	if n := len(watched.enums); n > 1 && slices.Contains(watched.enums[:n-1], node.Parent) {
		watched.mixed = true
		noteOrder()
	}
	c.computeEnumMemberValues(node.Parent)
	return c.enumMemberLinks.Get(node).value
}

func (c *Checker) computeEnumMemberValues(node *ast.Node) {
	nodeLinks := c.nodeLinks.Get(node)
	if !(nodeLinks.flags&NodeCheckFlagsEnumValuesComputed != 0) {
		nodeLinks.flags |= NodeCheckFlagsEnumValuesComputed
		if len(watched.enums) == 0 {
			watched.inOrder = append(watched.inOrder, node)
		}
		watched.enums = append(watched.enums, node)
		autoValue := new(jsnum.Number)
		var previous *ast.Node
		for _, member := range node.Members() {
			result := c.computeEnumMemberValue(member, autoValue, previous)
			c.enumMemberLinks.Get(member).value = result
			if value, isNumber := result.Value.(jsnum.Number); isNumber {
				nextValue := value + 1
				autoValue = &nextValue
			} else {
				autoValue = nil
			}
			previous = member
		}
		watched.enums = watched.enums[:len(watched.enums)-1]
	}
}

// EnumOrder has the enums in the order in which this copy came to them, if they
// needed each other. Otherwise the order makes no difference.
func EnumOrder() []*ast.Node {
	if !watched.mixed {
		return nil
	}
	return watched.inOrder
}

// ComputeEnums gives enums the values that they get in this order.
func (c *Checker) ComputeEnums(order []*ast.Node) {
	for _, node := range order {
		c.computeEnumMemberValues(node)
	}
}

func (c *Checker) getDeclaredTypeOfEnum(symbol *ast.Symbol) *Type {
	links := c.declaredTypeLinks.Get(symbol)
	if !(links.declaredType != nil) {
		var memberTypeList []*Type
		for _, declaration := range symbol.Declarations() {
			if declaration.Kind == ast.KindEnumDeclaration {
				if slices.Contains(watched.enums, declaration) {
					// The members after the one that needs this type have no values yet.
					watched.mixed = true
					noteOrder()
				}
				for _, member := range declaration.Members() {
					if !ast.HasDynamicName(member) {
						memberSymbol := c.getSymbolOfDeclaration(member)
						value := c.getEnumMemberValue(member).Value
						var memberType *Type
						if value != nil {
							memberType = c.getEnumLiteralType(value, symbol, memberSymbol)
						} else {
							memberType = c.createComputedEnumType(memberSymbol)
						}
						c.declaredTypeLinks.Get(memberSymbol).declaredType = c.getFreshTypeOfLiteralType(memberType)
						memberTypeList = append(memberTypeList, memberType)
					}
				}
			}
		}
		var enumType *Type
		if len(memberTypeList) != 0 {
			enumType = c.getUnionTypeEx(memberTypeList, UnionReductionLiteral, &TypeAlias{symbol: symbol}, nil /*origin*/)
		} else {
			enumType = c.createComputedEnumType(symbol)
		}
		if enumType.flags&TypeFlagsUnion != 0 {
			enumType.flags |= TypeFlagsEnumLiteral
			enumType.symbol = symbol
		}
		links.declaredType = enumType
	}
	return links.declaredType
}

func (c *Checker) checkComputedPropertyName(node *ast.Node) *Type {
	links := c.typeNodeLinks.Get(node)
	if links.resolvedType == nil {
		links.resolvedType = c.circularConstraintType
		if isInvalidComputedPropertyName(node) {
			links.resolvedType = c.errorType
			return links.resolvedType
		}
		links.resolvedType = c.checkExpression(node.Expression())
		// This will allow types number, string, symbol or any. It will also allow enums, the unknown
		// type, and any union of these types (like string | number).
		if links.resolvedType.flags&TypeFlagsNullable != 0 ||
			!c.isTypeAssignableToKind(links.resolvedType, TypeFlagsStringLike|TypeFlagsNumberLike|TypeFlagsESSymbolLike) &&
				!c.isTypeAssignableTo(links.resolvedType, c.stringNumberSymbolType) {
			c.error(node, diagnostics.A_computed_property_name_must_be_of_type_string_number_symbol_or_any)
		}
	} else if links.resolvedType == c.circularConstraintType {
		noteOrder()
	}
	return links.resolvedType
}

func (c *Checker) getResolvedTypeParameterDefault(t *Type) *Type {
	d := t.AsTypeParameter()
	if d.resolvedDefaultType == nil {
		if d.target != nil {
			targetDefault := c.getResolvedTypeParameterDefault(d.target)
			if targetDefault != nil {
				d.resolvedDefaultType = c.instantiateType(targetDefault, d.mapper)
			} else {
				d.resolvedDefaultType = c.noConstraintType
			}
		} else {
			// To block recursion, set the initial value to the resolvingDefaultType.
			d.resolvedDefaultType = c.resolvingDefaultType
			defaultType := c.noConstraintType
			if t.symbol != nil {
				for _, decl := range t.symbol.Declarations() {
					if ast.IsTypeParameterDeclaration(decl) && decl.AsTypeParameterDeclaration().DefaultType != nil {
						defaultType = c.getTypeFromTypeNode(decl.AsTypeParameterDeclaration().DefaultType)
						break
					}
				}
			}
			if d.resolvedDefaultType == c.resolvingDefaultType {
				// If we have not been called recursively, set the correct default type.
				d.resolvedDefaultType = defaultType
			}
		}
	} else if d.resolvedDefaultType == c.resolvingDefaultType {
		// If we are called recursively for this type parameter, mark the default as circular.
		noteOrder()
		d.resolvedDefaultType = c.circularConstraintType
	}
	return d.resolvedDefaultType
}

func (c *Checker) markPropertyAsReferenced(prop *ast.Symbol, nodeForCheckWriteOnly *ast.Node, isSelfTypeAccess bool) {
	if prop.Flags()&ast.SymbolFlagsClassMember == 0 || prop.ValueDeclaration() == nil {
		return
	}
	hasPrivateModifier := ast.HasModifier(prop.ValueDeclaration(), ast.ModifierFlagsPrivate)
	hasPrivateIdentifier := prop.ValueDeclaration().Name() != nil && ast.IsPrivateIdentifier(prop.ValueDeclaration().Name())
	if !hasPrivateModifier && !hasPrivateIdentifier {
		return
	}
	if nodeForCheckWriteOnly != nil && ast.IsWriteOnlyAccess(nodeForCheckWriteOnly) && prop.Flags()&ast.SymbolFlagsSetAccessor == 0 {
		return
	}
	if isSelfTypeAccess {
		// Find any FunctionLikeDeclaration because those create a new 'this' binding. But this should only matter for methods (or getters/setters).
		containingMethod := ast.FindAncestor(nodeForCheckWriteOnly, ast.IsFunctionLikeDeclaration)
		if containingMethod != nil && containingMethod.Symbol() == prop {
			return
		}
	}
	target := prop
	if prop.CheckFlags()&ast.CheckFlagsInstantiated != 0 {
		target = c.valueSymbolLinks.Get(prop).target
	}
	links := c.symbolReferenceLinks.Get(target)
	if c.compilerOptions.NoUnusedLocals.IsTrue() && watched.checked != nil {
		from := watched.file
		if nodeForCheckWriteOnly != nil {
			from = ast.GetSourceFileOfNode(nodeForCheckWriteOnly)
		}
		if at := prop.ValueDeclaration(); ast.GetSourceFileOfNode(at) == from {
			delete(watched.away, target)
		} else {
			if links.referenceKinds == 0 {
				watched.away[target] = true
			}
			if !slices.Contains(watched.reads, at) {
				watched.reads = append(watched.reads, at)
			}
		}
	}
	links.referenceKinds |= ast.SymbolFlagsAll
}

// isReferenced decides whether to report a private member as unused. A checker
// that has seen another file read the member does not.
func (c *Checker) isReferenced(symbol *ast.Symbol) bool {
	referenced := c.symbolReferenceLinks.Get(symbol).referenceKinds != 0
	if watched.checked != nil {
		at := symbol.ValueDeclaration()
		if referenced && watched.away[symbol] {
			noteOrder()
		} else if !referenced && at != nil && (ast.HasModifier(at, ast.ModifierFlagsPrivate) || at.Name() != nil && ast.IsPrivateIdentifier(at.Name())) {
			watched.unused = append(watched.unused, at)
		}
	}
	return referenced
}

func (c *Checker) getVariances(t *Type) []VarianceFlags {
	// Arrays and tuples are known to be covariant, no need to spend time computing this.
	if t == c.globalArrayType || t == c.globalReadonlyArrayType || t.objectFlags&ObjectFlagsTuple != 0 {
		return c.arrayVariances
	}
	return c.watchVariances(t.symbol, t.AsInterfaceType().TypeParameters())
}

func (c *Checker) getAliasVariances(symbol *ast.Symbol) []VarianceFlags {
	return c.watchVariances(symbol, c.typeAliasLinks.Get(symbol).typeParameters)
}

func (c *Checker) watchVariances(symbol *ast.Symbol, typeParameters []*Type) []VarianceFlags {
	links := c.varianceLinks.Get(symbol)
	if known := links.variances; len(known) > 0 {
		if len(watched.variances) > 0 {
			if slices.Contains(watched.circles, symbol) {
				noteStart(watched.variances[0])
			}
		} else if cap(known) == len(known) && watched.checked != nil {
			// The room for one more shows that the list has this type.
			links.variances = append(make([]VarianceFlags, 0, len(known)+1), known...)
			watched.asked = append(watched.asked, symbol)
		}
		return known
	}
	if at := slices.Index(watched.variances, symbol); at >= 0 {
		if at < len(watched.variances)-1 {
			noteCircle(watched.variances[at:])
		}
		return c.getVariancesWorker(symbol, typeParameters)
	}
	if len(watched.variances) == 0 && watched.checked != nil {
		watched.from = len(c.typeResolutions)
		watched.asked = append(watched.asked, symbol)
	}
	watched.variances = append(watched.variances, symbol)
	variances := c.getVariancesWorker(symbol, typeParameters)
	watched.variances = watched.variances[:len(watched.variances)-1]
	return variances
}

func noteCircle(symbols []*ast.Symbol) {
	if watched.checked == nil {
		return
	}
	noteStart(watched.variances[0])
	for _, s := range symbols {
		if !slices.Contains(watched.circles, s) {
			watched.circles = append(watched.circles, s)
		}
	}
}

func noteStart(symbol *ast.Symbol) {
	if !slices.Contains(watched.starts, symbol) {
		watched.starts = append(watched.starts, symbol)
	}
}

// mostStarts is the largest number of checkers that VariancesHold makes. Each
// takes about 10 milliseconds.
const mostStarts = 40

// VariancesHold says whether the generic types that needed each other's variance
// have the same one wherever a checker starts. The first type can be any that
// was a start here. A new checker tries each of them.
func (c *Checker) VariancesHold() bool {
	for _, s := range watched.asked {
		if slices.Contains(watched.circles, s) {
			noteStart(s)
		}
	}
	starts, circles := watched.starts, watched.circles
	if len(starts) > mostStarts {
		return false
	}
	for i := range starts {
		other, _ := NewChecker(c.program, nil)
		for j := range starts {
			other.varianceOf(starts[(i+j)%len(starts)])
		}
		for _, s := range circles {
			known := other.varianceLinks.Get(other.getSymbolOfDeclaration(s.Declarations()[0])).variances
			if len(known) > 0 && !slices.Equal(known, c.varianceLinks.Get(s).variances) {
				return false
			}
		}
	}
	return true
}

// varianceOf finds the variance of a type that another checker knows.
func (c *Checker) varianceOf(symbol *ast.Symbol) {
	symbol = c.getSymbolOfDeclaration(symbol.Declarations()[0])
	t := c.getDeclaredTypeOfSymbol(symbol)
	if symbol.Flags()&ast.SymbolFlagsTypeAlias != 0 {
		c.getAliasVariances(symbol)
	} else {
		c.getVariances(t)
	}
}

// Claims calls show with declarations and what this checker found out about
// them. Two checkers that say different things about the same one could give
// different errors.
//
// For a generic type whose variance was needed, that is the variance and whether
// the type is in a circle. A checker that didn't come across the circle didn't
// find out if the variance depends on where that starts. For a private member,
// it is whether another file reads it or its own file doesn't use it.
func (c *Checker) Claims(show func(declaration *ast.Node, yes bool, list []int)) {
	for _, member := range watched.reads {
		show(member, true, nil)
	}
	for _, member := range watched.unused {
		show(member, false, nil)
	}
	seen := map[*ast.Symbol]bool{}
	for i, s := range slices.Concat(watched.circles, watched.asked) {
		if !seen[s] {
			seen[s] = true
			var list []int
			for _, v := range c.varianceLinks.Get(s).variances {
				list = append(list, int(v))
			}
			show(s.Declarations()[0], i < len(watched.circles), list)
		}
	}
}
