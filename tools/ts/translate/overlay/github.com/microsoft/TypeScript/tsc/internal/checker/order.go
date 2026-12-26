package checker

import (
	"context"
	"slices"
	"strings"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/core"
	"github.com/microsoft/TypeScript/tsc/internal/diagnostics"
	"github.com/microsoft/TypeScript/tsc/internal/evaluator"
	"github.com/microsoft/TypeScript/tsc/internal/jsnum"
	"github.com/microsoft/TypeScript/tsc/internal/nodebuilder"
	"github.com/microsoft/TypeScript/tsc/internal/printer"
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

	done    map[*ast.SourceFile]bool            // files that this copy has checked
	early   map[*ast.SourceFile]*ast.SourceFile // files with an error that was found before that, and while which file was checked
	dropped map[*ast.SourceFile]bool            // files with an error that Go drops
	late    bool                                // the errors that the checker keeps for last are being written
	anew    bool                                // the next one could have needed a type that nobody needed before
	wrote   bool                                // a type was written since the last error, in more than a name
	keeps   *ast.Node                           // the place of the one that is being written
	never   []func()                            // writes those that Go drops because it is writing others
	peeks   bool                                // an error is only written to see which file it is in
	peeked  *ast.SourceFile
	trial   bool                     // this checker only tries whether an error gets lost
	raised  map[*ast.SourceFile]bool // files with an error that came up, if that is all that matters
	prefix  []*ast.Diagnostic        // errors before copies separate to try different places
	place   *ast.Node                // the errors here don't count for that
	writes  Writes
	hints   []*ast.Diagnostic // what the checker writes then that nobody sees
	doubt   bool              // about the file that is being checked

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

	limits int // how often an error came up that noteOrder counts too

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
		forgetErrors()
	}
	if watched.dropped[file] {
		noteOrder() // The file seems to have fewer errors now.
	}
	watched.done[file], watched.doubt = true, false
	c.instantiationStack = make([]*Type, 0, deepTypes)
	c.freeRelater = nil
}

func forgetErrors() {
	watched.done, watched.early, watched.dropped = map[*ast.SourceFile]bool{}, map[*ast.SourceFile]*ast.SourceFile{}, map[*ast.SourceFile]bool{}
	watched.writes, watched.away = Writes{}, map[*ast.Symbol]bool{}
	watched.prefix = nil
	watched.trial, watched.raised, watched.place, watched.never, watched.keeps = false, nil, nil, nil, nil
	watched.late, watched.peeks, watched.wrote = false, false, false
}

// Writes has the places where the checker wrote a type, almost always into an
// error, and could have needed something for that which nobody needed before. If an
// error comes up then, Go may drop it.
type Writes map[*ast.Node]int

const (
	AtOnce   = 1 << iota // It wrote the type while it checked something.
	AtTheEnd             // It wrote an error that it keeps for last.
)

// FoundWrites has those that this checker came by, in any file.
func FoundWrites() Writes { return watched.writes }

func noteWrite(at *ast.Node, when int) {
	if at == nil {
		at = watched.keeps
	}
	if at != nil && watched.checked != nil {
		watched.writes[at] |= when
	}
}

// Alone checks one file with this new checker. It lists the files with an error
// that Go drops.
func (c *Checker) Alone(ctx context.Context, file *ast.SourceFile, checked map[*ast.SourceFile]int) map[*ast.SourceFile]bool {
	forgetErrors()
	watched.trial = true
	c.WatchErrors(file, checked)
	c.GetDiagnostics(ctx, file)
	return watched.dropped
}

// Starts gives the ways in which another file could get to places in one
// declaration or expression. Each is a list for BringUp. Another file can start at
// any declaration around the places, or have one of the places itself worked out
// first, if the type of a variable depends on that.
//
// Other files don't always need all of this. Then BringUp can find an error that Go
// never drops, which only costs time.
func Starts(places []*ast.Node) (starts [][]*ast.Node) {
	inner := Innermost(places[0])
	nodes := Around(inner)
	if len(nodes) == 0 || nodes[0] != inner {
		nodes = slices.Insert(nodes, 0, inner)
	}
	slices.Reverse(nodes)
	var hides *ast.Node // a function whose result doesn't depend on its body
	for i, node := range nodes {
		if hides != nil && isInBody(node, hides) {
			nodes = nodes[:i]
			break
		}
		if ast.IsFunctionLike(node) {
			hides = nil
			// A constructor and any function in JavaScript can give a class its members.
			if (node.Type() != nil || ast.IsSetAccessorDeclaration(node)) && !ast.IsInJSFile(node) {
				hides = node
			}
		}
	}
	for i := range nodes {
		starts = append(starts, nodes[i:])
	}
	if nodes[len(nodes)-1] == inner && ast.IsExpressionNode(inner) {
		if loop := inner.Parent; loop != nil && ast.IsForInOrOfStatement(loop) && loop.Expression() == inner && ast.IsVariableDeclarationList(loop.Initializer()) {
			// The variable can be what needs this.
			starts = append(starts, loop.Initializer().AsVariableDeclarationList().Declarations.Nodes)
		}
		for _, at := range places {
			if at != inner && ast.IsExpressionNode(at) {
				starts = append(starts, []*ast.Node{at})
			}
		}
	}
	return starts
}

// StartTrial works out the first node of one or more trials. Only trials
// with exactly the same starting node and mode may share the result. Each
// copy then finishes one trial in isolation, including deferred diagnostics.
func (c *Checker) StartTrial(first *ast.Node, checked map[*ast.SourceFile]int, quick bool) {
	forgetErrors()
	if quick {
		// Keep the diagnostics until the copy knows which place to leave out.
		watched.raised = map[*ast.SourceFile]bool{}
		watched.prefix = []*ast.Diagnostic{}
	} else {
		watched.trial = true
		c.serializationLevel = maxSerializationLevel - 1
	}
	c.WatchErrors(nil, checked)
	c.currentNode = first
	c.workOut(first)
}

// BringUp continues a trial as if the checker was writing an error.
// It lists the files with an error that Go drops.
func (c *Checker) BringUp(rest []*ast.Node) map[*ast.SourceFile]bool {
	for _, node := range rest {
		c.currentNode = node
		c.workOut(node)
	}
	c.currentNode = nil
	c.serializationLevel = 0
	c.produceDeferredDiagnostics()
	return watched.dropped
}

// ComesUp is the quick way to find out that BringUp can't find anything. It lists
// the files with an error that comes up at all while this new checker works out all
// nodes of all starts. It writes every type, even deep inside the texts of other
// errors. So an error that doesn't come up here doesn't come up with one start.
//
// If there is only one place, the error at that place doesn't count. It can't get
// lost because of itself.
func (c *Checker) ComesUp(starts [][]*ast.Node, places []*ast.Node) map[*ast.SourceFile]bool {
	if len(places) == 1 {
		watched.place = places[0]
	}
	prefix := watched.prefix
	watched.prefix = nil
	for _, d := range prefix {
		raise(d)
	}
	seen := map[*ast.Node]bool{starts[0][0]: true}
	for _, start := range starts {
		for _, node := range start {
			if !seen[node] {
				seen[node] = true
				c.currentNode = node
				c.workOut(node)
			}
		}
	}
	c.currentNode = nil
	c.produceDeferredDiagnostics()
	return watched.raised
}

func raise(diagnostic *ast.Diagnostic) {
	if watched.prefix != nil {
		watched.prefix = append(watched.prefix, diagnostic)
		return
	}
	in, at := diagnostic.File(), watched.place
	if at == nil || ast.GetSourceFileOfNode(at) != in || diagnostic.Pos() < at.Pos() || diagnostic.End() > at.End() {
		watched.raised[in] = true
	}
}

// mostTexts is how many texts ComesUp writes inside each other. An error only comes
// up once, so there is an end to that anyway.
const mostTexts = 20

func isInBody(node, of *ast.Node) bool {
	for ; node != nil; node = node.Parent {
		if node.Parent == of {
			return node == of.Body()
		}
	}
	return false
}

// Innermost gives the declaration, type or whole expression that a node is in,
// whichever is the smallest. The checker doesn't work out less than that at once. An
// expression counts because the type of a variable can depend on code before it.
func Innermost(at *ast.Node) *ast.Node {
	inner := at
	for ; at != nil; at = at.Parent {
		if isDeclarationOrType(at) {
			if ast.IsExpressionNode(inner) {
				return inner
			}
			return at
		}
		if ast.IsExpressionNode(at) {
			inner = at
		}
	}
	return inner
}

// Around lists the declarations and types around a node, and the node itself if it
// is one. It leaves out those that the checker can only get to with what is around
// them.
func Around(at *ast.Node) (nodes []*ast.Node) {
	for ; at != nil; at = at.Parent {
		if isDeclarationOrType(at) {
			nodes = append(nodes, at)
		}
	}
	return nodes
}

func isDeclarationOrType(node *ast.Node) bool {
	return ast.IsTypeNode(node) || ast.IsFunctionLike(node) && node.Body() != nil || ast.IsClassLike(node) || ast.IsInterfaceDeclaration(node) || ast.IsTypeOrJSTypeAliasDeclaration(node) ||
		ast.IsTypeParameterDeclaration(node) || ast.IsEnumMember(node) || ast.IsVariableDeclaration(node) || ast.IsParameterDeclaration(node) || ast.IsPropertyDeclaration(node) ||
		ast.IsAnyExportAssignment(node) || assignsMember(node)
}

// assignsMember is for JavaScript, where this.x = 1 declares a member of a class.
func assignsMember(node *ast.Node) bool { return ast.IsBinaryExpression(node) && node.Symbol() != nil }

// declared lists a declaration, or those in its pattern.
func declared(node *ast.Node) (list []*ast.Node) {
	if name := node.Name(); name != nil && ast.IsBindingPattern(name) {
		for _, element := range name.Elements() {
			if element.Name() != nil {
				list = append(list, declared(element)...)
			}
		}
		return list
	}
	if node.Symbol() == nil {
		return nil
	}
	return []*ast.Node{node}
}

func (c *Checker) workOut(node *ast.Node) {
	switch {
	case ast.IsTypeNode(node):
		t := c.getTypeFromTypeNode(node)
		c.getPropertiesOfType(t)
	case ast.IsTypeParameterDeclaration(node):
		t := c.getDeclaredTypeOfTypeParameter(c.getSymbolOfDeclaration(node))
		c.getConstraintOfTypeParameter(t)
		c.getDefaultFromTypeParameter(t)
	case ast.IsEnumMember(node):
		c.getEnumMemberValue(node)
	case ast.IsFunctionLike(node):
		sig := c.getSignatureFromDeclaration(node)
		c.getReturnTypeOfSignature(sig)
		c.getTypePredicateOfSignature(sig)
	case ast.IsClassLike(node), ast.IsInterfaceDeclaration(node), ast.IsTypeOrJSTypeAliasDeclaration(node):
		t := c.getDeclaredTypeOfSymbol(c.getSymbolOfDeclaration(node))
		c.getPropertiesOfType(t)
		if ast.IsClassLike(node) {
			c.getPropertiesOfType(c.getTypeOfSymbol(c.getSymbolOfDeclaration(node)))
		}
	case !isDeclarationOrType(node):
		if ast.IsExpressionNode(node) {
			c.checkExpressionCached(node)
		}
	default:
		for _, name := range declared(node) {
			c.getTypeOfSymbol(c.getSymbolOfDeclaration(name))
		}
	}
}

// FoundEarly lists the files with an error that came up before the checker got to
// them, or that Go drops then. It says which file was being checked.
func FoundEarly() map[*ast.SourceFile]*ast.SourceFile { return watched.early }

func foundEarly(in *ast.SourceFile) {
	if _, ok := watched.early[in]; !ok {
		watched.early[in] = watched.file
	}
}

// drop is for an error that comes up in a file, and that Go doesn't add. The
// checker finds each error only once, so this one is lost, unless the file was
// checked before or by another checker. See compiler.CouldLose.
func drop(in *ast.SourceFile) {
	if in == nil || watched.done[in] {
		noteOrder()
	}
	if _, checked := watched.checked[in]; checked {
		foundEarly(in)
		watched.dropped[in] = true
	}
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
	if _, early := watched.early[watched.file]; early || watched.doubt {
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
// those that a comment in the file hides or that are only hints in JavaScript.
func (c *Checker) FoundIn(file *ast.SourceFile) []*ast.Diagnostic {
	list := c.diagnostics.GetDiagnosticsForFile(file)
	for _, hint := range watched.hints {
		if hint.File() == file {
			list = append(slices.Clip(list), hint)
		}
	}
	return list
}

func (c *Checker) addSuggestionDiagnostic(diagnostic *ast.Diagnostic) *ast.Diagnostic {
	// Discard diagnostics created while at the maximum number of recursive TypeToString invocations.
	if watched.raised != nil {
		raise(diagnostic)
	}
	if c.serializationLevel < maxSerializationLevel {
		if watched.late && watched.checked != nil {
			watched.hints = append(watched.hints, diagnostic)
			if in := diagnostic.File(); in != watched.file && !watched.done[in] {
				foundEarly(in)
			}
		}
		return c.suggestionDiagnostics.Add(diagnostic)
	}
	return diagnostic
}

func (c *Checker) addDiagnostic(diagnostic *ast.Diagnostic) *ast.Diagnostic {
	in := diagnostic.File()
	if watched.raised != nil {
		raise(diagnostic)
		return diagnostic
	}
	if watched.peeks {
		watched.peeked = in
		return diagnostic
	}
	_, checked := watched.checked[in]
	limit := in == nil || circularOrTooDeep(diagnostic.Code())
	if limit {
		watched.limits++
	}
	// Discard diagnostics created while at the maximum number of recursive TypeToString invocations.
	if c.serializationLevel >= maxSerializationLevel {
		if limit {
			noteOrder()
		}
		noteWritten(diagnostic)
		drop(in)
		return diagnostic
	}
	noteWritten(diagnostic)
	if limit {
		noteOrder()
	} else if checked && in != watched.file {
		watched.elsewhere = append(watched.elsewhere, diagnostic)
		if !watched.done[in] {
			foundEarly(in)
		}
	}
	return c.diagnostics.Add(diagnostic)
}

// noteWritten is for an error with a type in its text. Its own place can be in
// another file than what the checker was looking at.
func noteWritten(diagnostic *ast.Diagnostic) {
	if watched.wrote && watched.checked != nil && diagnostic.File() != nil {
		noteWrite(nodeAt(diagnostic.File(), diagnostic.Pos()), AtOnce)
	}
	watched.wrote = false
}

// nodeAt finds the innermost node at a position.
func nodeAt(file *ast.SourceFile, pos int) *ast.Node {
	node := file.AsNode()
	for inner := node; inner != nil; {
		node, inner = inner, nil
		node.ForEachChild(func(child *ast.Node) bool {
			if child.Pos() <= pos && pos < child.End() {
				inner = child
			}
			return inner != nil
		})
	}
	return node
}

func (c *Checker) addDeferredDiagnostic(callback func()) {
	at := c.currentNode
	if watched.late && watched.raised == nil {
		noteWrite(at, AtTheEnd)
		if watched.trial {
			c.peek(callback)
			return
		}
		watched.never = append(watched.never, callback)
		if at != nil {
			drop(ast.GetSourceFileOfNode(at))
		}
		return
	}
	c.deferredDiagnosticCallbacks = append(c.deferredDiagnosticCallbacks, func() {
		watched.anew, watched.keeps = true, at
		if callback(); watched.anew {
			noteWrite(at, AtTheEnd)
		}
		watched.keeps = nil
	})
}

// peek finds out which file loses an error that Go doesn't write.
func (c *Checker) peek(callback func()) {
	if watched.peeks {
		return
	}
	watched.peeks, watched.peeked = true, nil
	callback()
	watched.peeks = false
	if watched.peeked != nil {
		drop(watched.peeked)
	}
}

// produceDeferredDiagnostics drops the errors that would be deferred while it
// writes others, as Go does.
func (c *Checker) produceDeferredDiagnostics() {
	watched.late = true
	for i := 0; i < len(c.deferredDiagnosticCallbacks); i++ {
		c.deferredDiagnosticCallbacks[i]() // ComesUp can add more of them now.
	}
	watched.late = false
	c.deferredDiagnosticCallbacks = nil
}

func circularOrTooDeep(code int32) bool {
	switch code {
	case 1062, 2303, 2310, 2313, 2321, 2456, 2502, 2506, 2563, 2577, 2589, 2590, 2615, 2716, 2859, 4109, 4110, 5114, 5115, 7022, 7023, 7024:
		return true
	}
	return false
}

// WrittenLast says whether the checker keeps such errors for the end of a file. If
// another one comes up while it writes them, Go drops that.
func WrittenLast(code int32) bool {
	switch code {
	case 2339, 2488, 2504, 2550, 2551, 2568, 2576, 2812:
		return true
	}
	return false
}

// noteReturn is for a function whose return type is needed while it is being
// worked out, which Go does without. In a circle of several functions, the results
// then depend on which one came first. If two types are compared, that can be so
// for one function as well, because Go remembers which types were equal.
func (c *Checker) noteReturn(sig *Signature, alone bool) {
	if of := sig.getComposite(); of != nil {
		for _, one := range of.signatures {
			c.noteReturn(one, alone)
		}
		return
	}
	if sig.resolvedReturnType != nil {
		return
	}
	if start := c.findResolutionCycleStartIndex(sig, TypeSystemPropertyNameResolvedReturnType); start >= 0 && (alone || start < len(c.typeResolutions)-1) && !onlyHere(c.typeResolutions[start:]) {
		noteOrder()
	}
}

// inside says whether a declaration is in the body of a function with a written
// return type. No other file can need its type.
func inside(at *ast.Node) bool {
	if ast.IsBinaryExpression(at) || ast.IsAccessExpression(at) {
		return false // In JavaScript, this.x = 1 declares a member of the class.
	}
	for ; at.Parent != nil; at = at.Parent {
		if of := at.Parent; ast.IsFunctionLike(of) && of.Type() != nil && of.Body() == at {
			return true
		}
	}
	return false
}

// The functions below are Go's own, apart from watching.

// Only the error about a missing property calls this. For most types it needs
// nothing new, unless the text shows more of the type than a name.
func (c *Checker) typeHasStaticProperty(propName string, containingType *Type) bool {
	of := containingType.symbol
	anew := containingType.flags&TypeFlagsUnionOrIntersection != 0 || of != nil && of.Flags()&(ast.SymbolFlagsVariable|ast.SymbolFlagsProperty|ast.SymbolFlagsAccessor|ast.SymbolFlagsAlias) != 0
	watched.anew = anew
	if of != nil {
		prop := c.getPropertyOfType(c.getTypeOfSymbol(of), propName)
		watched.anew = anew // Another error can have come up in between.
		return prop != nil && prop.ValueDeclaration() != nil && ast.IsStatic(prop.ValueDeclaration())
	}
	return false
}

func (c *Checker) getTypeOfPropertyOfType(t *Type, name string) *Type {
	if prop := c.getPropertyOfType(t, name); prop != nil {
		t := c.getTypeOfSymbol(prop)
		watched.anew = true
		return t
	}
	return nil
}

func (c *Checker) typeToStringEx(t *Type, enclosingDeclaration *ast.Node, flags TypeFormatFlags, vc *VerbosityContext) string {
	// Serialization of types can lead to (lazy) resolution of members, which can cause diagnostics that again require
	// serialization of types. This can potentially result in infinite recursion and stack overflows. To prevent that,
	// after a certain number of recursive invocations the function simply returns "?".
	if c.serializationLevel >= maxSerializationLevel && (watched.raised == nil || c.serializationLevel >= mostTexts) {
		watched.wrote = true
		noteWrite(c.currentNode, AtOnce)
		return "?"
	}
	newLine := ""
	if flags&TypeFormatFlagsMultilineObjectLiterals != 0 {
		newLine = "\n"
	}
	writer := printer.NewTextWriter(newLine, 0)
	noTruncation := ((vc == nil || vc.MaxTruncationLength == 0) && c.compilerOptions.NoErrorTruncation == core.TSTrue) || (flags&TypeFormatFlagsNoTruncation != 0)
	combinedFlags := toNodeBuilderFlags(flags) | nodebuilder.FlagsIgnoreErrors
	if noTruncation {
		combinedFlags = combinedFlags | nodebuilder.FlagsNoTruncation
	}
	nodeBuilder, release := c.getNodeBuilder()
	defer release()
	oldVerbosity := nodeBuilder.verbosity
	nodeBuilder.verbosity = vc
	defer func() {
		nodeBuilder.verbosity = oldVerbosity
	}()
	at := c.currentNode
	c.serializationLevel++
	typeNode := nodeBuilder.TypeToTypeNode(t, enclosingDeclaration, combinedFlags, nodebuilder.InternalFlagsNone, nil)
	c.serializationLevel--
	if typeNode == nil {
		panic("should always get typenode")
	}
	// The unresolved type gets a synthesized comment on `any` to hint to users that it's not a plain `any`.
	// Otherwise, we always strip comments out.
	var p *printer.Printer
	if t == c.unresolvedType {
		p = createPrinterWithDefaults(nodeBuilder.EmitContext())
	} else {
		p = createPrinterWithRemoveComments(nodeBuilder.EmitContext())
	}
	var sourceFile *ast.SourceFile
	if enclosingDeclaration != nil {
		sourceFile = ast.GetSourceFileOfNode(enclosingDeclaration)
	}
	p.Write(typeNode, sourceFile, writer, nil)
	result := writer.String()
	if strings.ContainsAny(result, "{([<") {
		// It has more of a type than its name.
		watched.anew, watched.wrote = true, true
		noteWrite(at, AtOnce)
	}

	maxLength := defaultMaximumTruncationLength * 2
	if vc != nil && vc.MaxTruncationLength > 0 {
		maxLength = vc.MaxTruncationLength * 10 // hard cutoff matching Strada's absoluteMaximumLength
	}
	if noTruncation {
		maxLength = noTruncationMaximumTruncationLength * 2
	}
	if maxLength > 0 && result != "" && len(result) >= maxLength {
		if vc != nil {
			vc.Truncated = true
		}
		return result[0:maxLength-len("...")] + "..."
	}
	return result
}

func (c *Checker) getContextualReturnType(functionDecl *ast.Node, contextFlags ContextFlags) *Type {
	// If the containing function has a return type annotation, is a constructor, or is a get accessor whose
	// corresponding set accessor has a type annotation, return statements in the function are contextually typed
	returnType := c.getReturnTypeFromAnnotation(functionDecl)
	if returnType != nil {
		return returnType
	}
	// Otherwise, if the containing function is contextually typed by a function type with exactly one call signature
	// and that call signature is non-generic, return statements are contextually typed by the return type of the signature
	signature := c.getContextualSignatureForFunctionLikeDeclaration(functionDecl)
	resolving := signature != nil && c.isResolvingReturnTypeOfSignature(signature)
	if resolving {
		c.noteReturn(signature, false)
	}
	if signature != nil && !resolving {
		returnType := c.getReturnTypeOfSignature(signature)
		functionFlags := ast.GetFunctionFlags(functionDecl)
		if functionFlags&ast.FunctionFlagsGenerator != 0 {
			return c.filterType(returnType, func(t *Type) bool {
				return t.flags&(TypeFlagsAnyOrUnknown|TypeFlagsVoid|TypeFlagsInstantiableNonPrimitive) != 0 || c.checkGeneratorInstantiationAssignabilityToReturnType(t, functionFlags, nil /*errorNode*/)
			})
		}
		if functionFlags&ast.FunctionFlagsAsync != 0 {
			return c.filterType(returnType, func(t *Type) bool {
				return t.flags&(TypeFlagsAnyOrUnknown|TypeFlagsVoid|TypeFlagsInstantiableNonPrimitive) != 0 || c.getAwaitedTypeOfPromise(t) != nil
			})
		}
		return returnType
	}
	iife := ast.GetImmediatelyInvokedFunctionExpression(functionDecl)
	if iife != nil {
		return c.getContextualType(iife, contextFlags)
	}
	return nil
}

func (c *Checker) getNonCircularReturnTypeOfSignature(sig *Signature) *Type {
	if c.isResolvingReturnTypeOfSignature(sig) {
		c.noteReturn(sig, true)
		return c.anyType
	}
	return c.getReturnTypeOfSignature(sig)
}

// A circle of one is always entered at the same place, except in a loop. There, a
// variable that is assigned can be a part of the circle that isn't in this list.
func (c *Checker) pushTypeResolution(target TypeSystemEntity, propertyName TypeSystemPropertyName) bool {
	resolutionCycleStartIndex := c.findResolutionCycleStartIndex(target, propertyName)
	if resolutionCycleStartIndex >= 0 {
		if len(c.typeResolutions)-resolutionCycleStartIndex > 1 || len(c.flowLoopStack) > 0 {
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
	hidden := true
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
		hidden = hidden && inside(at)
	}
	return hidden || watched.checked != nil && NobodyImports(watched.file)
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
//
// It also finds out which files lost an error that Go never wrote.
func (c *Checker) ConstraintsHold() bool {
	never := watched.never
	watched.never = nil
	for _, callback := range never {
		c.peek(callback)
	}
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

func (c *Checker) checkExportSpecifier(node *ast.ExportSpecifierNode) {
	c.checkAliasSymbol(node)
	hasModuleSpecifier := node.Parent.Parent.ModuleSpecifier() != nil
	c.checkModuleExportName(node.PropertyName(), hasModuleSpecifier)
	c.checkModuleExportName(node.Name(), true /*allowStringLiteral*/)

	if !hasModuleSpecifier {
		exportedName := node.PropertyNameOrName()
		if exportedName.Kind == ast.KindStringLiteral {
			return // Skip for invalid syntax like this: export { "x" }
		}
		// find immediate value referenced by exported name (SymbolFlags.Alias is set so we don't chase down aliases)
		symbol := c.resolveName(exportedName, exportedName.Text(), ast.SymbolFlagsValue|ast.SymbolFlagsType|ast.SymbolFlagsNamespace|ast.SymbolFlagsAlias, nil /*nameNotFoundMessage*/, true /*isUse*/, false)
		if symbol == nil {
			// The search for a similar name can go round in a circle of modules.
			noteOrder()
		}
		if symbol != nil && (symbol == c.undefinedSymbol || symbol == c.globalThisSymbol || symbol.Declarations() != nil && ast.IsGlobalSourceFile(ast.GetDeclarationContainer(symbol.Declarations()[0]))) {
			c.error(exportedName, diagnostics.Cannot_export_0_Only_local_declarations_can_be_exported_from_a_module, exportedName.Text())
		} else {
			c.markLinkedReferences(node, ReferenceHintExportSpecifier, nil /*propSymbol*/, nil /*parentType*/)
		}
	} else if c.program.GetEmitModuleFormatOfFile(ast.GetSourceFileOfNode(node)) == core.ModuleKindCommonJS &&
		ast.ModuleExportNameIsDefault(node.PropertyNameOrName()) {
		c.checkExternalEmitHelpers(node, ExternalEmitHelpersImportDefault)
	}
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
