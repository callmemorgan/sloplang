package compiler

import (
	"context"
	"os"
	"slices"
	"strconv"
	"strings"
	"sync"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/checker"
	"github.com/microsoft/TypeScript/tsc/internal/tracing"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
	"slop"
)

// Go gives each thread a checker of its own. Here each copy of the program gets
// one. The parent makes a checker, every copy starts from it and checks its share
// of the files, and the parent collects what the copies report. The parent's own
// checker stays as it was apart from marks on used imports, which writing
// JavaScript needs.
type shares struct {
	copies  int  // as many as Go has checkers
	wide    bool // whether to try manyCopies first
	used    int  // copies that the counts below come from
	numbers map[*ast.SourceFile]int
	globals []*ast.Diagnostic
	errors  []*ast.Diagnostic // of the whole program, once they are known
	checked bool
	fresh   counts // of a new checker
	added   counts // by all copies
}

// a collector gives the errors that a checker finds in a file.
type collector func(*checker.Checker, *ast.SourceFile) []*ast.Diagnostic

type counts struct{ symbols, types, instantiations int }

func countsOf(c *checker.Checker) counts {
	return counts{int(c.SymbolCount), int(c.TypeCount), int(c.TotalInstantiationCount)}
}

var sharesOf = map[*checkerPool]*shares{}

func newCheckerPoolWithTracing(program *Program, tr *tracing.Tracing) *checkerPool {
	copies := 4
	options := program.Options()
	if program.SingleThreaded() || tr != nil || options.GetEmitDeclarations() && !options.NoEmit.IsTrue() {
		// Writing declarations needs most of the types that checking finds, so
		// splitting the checking would only do that work twice.
		copies = 1
	} else if c := options.Checkers; c != nil {
		copies = *c
	}
	wide := copies == 4 && options.Checkers == nil && processors() >= manyCopies
	pool := &checkerPool{
		program:  program,
		checkers: make([]*checker.Checker, 1),
		locks:    make([]*sync.Mutex, 1),
		tracing:  tr,
	}
	sharesOf[pool] = &shares{copies: max(min(copies, len(program.files), 256), 1), wide: wide}
	return pool
}

// Go always uses four checkers if nobody asks for more. With eight copies the
// slowest one is done sooner, although all of them together do more work.
const manyCopies = 8

// processors counts the ones that this program may use.
func processors() (count int) {
	status, err := os.ReadFile("/proc/self/status")
	if err != nil {
		return 0
	}
	_, list, _ := strings.Cut(string(status), "\nCpus_allowed_list:")
	list, _, _ = strings.Cut(list, "\n")
	// This looks like 0-7,12-15.
	for part := range strings.SplitSeq(strings.TrimSpace(list), ",") {
		first, last, isRange := strings.Cut(part, "-")
		if !isRange {
			last = first
		}
		a, e1 := strconv.Atoi(first)
		b, e2 := strconv.Atoi(last)
		if e1 != nil || e2 != nil || b < a {
			return 0
		}
		count += b - a + 1
	}
	// A container can have less time than that, such as 200000 of every 100000
	// microseconds for two processors.
	if limit, err := os.ReadFile("/sys/fs/cgroup/cpu.max"); err == nil {
		quota, period, _ := strings.Cut(strings.TrimSpace(string(limit)), " ")
		q, e1 := strconv.Atoi(quota)
		p, e2 := strconv.Atoi(period)
		if e1 == nil && e2 == nil && p > 0 {
			count = min(count, max(q/p, 1))
		}
	}
	return count
}

func (p *checkerPool) createCheckers() {
	p.createChecker()
	if s := sharesOf[p]; s.copies > 1 && s.numbers == nil {
		s.numbers = p.program.FileNumbers()
	}
}

func (p *checkerPool) createChecker() {
	p.createCheckersOnce.Do(func() {
		files, s := p.program.files, sharesOf[p]
		var tracer *checker.Tracer
		if p.tracing != nil {
			tracer = checker.NewTracer(p.tracing, 0)
		}
		p.checkers[0], p.locks[0] = checker.NewChecker(p.program, tracer)
		s.fresh = countsOf(p.checkers[0])
		p.fileAssociations = make(map[*ast.SourceFile]*checker.Checker, len(files))
		for _, file := range files {
			p.fileAssociations[file] = p.checkers[0]
		}
	})
}

// FileNumbers gives each file its place in the program, counted from 1.
func (p *Program) FileNumbers() map[*ast.SourceFile]int {
	numbers := make(map[*ast.SourceFile]int, len(p.files))
	for i, file := range p.files {
		numbers[file] = i + 1
	}
	return numbers
}

// goShares gives the copy of each file that needs checking. Go shares out all of
// the files in this way.
func (p *Program) goShares(checked []*ast.SourceFile, copies int) map[*ast.SourceFile]int {
	files := p.files
	baseWeights := make([]int, len(files))
	importCounts := make([]int, len(files))
	isDeclarationFile := make([]bool, len(files))
	totalBaseWeight := 0
	declarationBaseWeight := 0
	for i, file := range files {
		baseWeight := getCheckerAssociationBaseWeight(file.NodeCount, len(file.Text()))
		totalBaseWeight += baseWeight
		if file.IsDeclarationFile {
			declarationBaseWeight += baseWeight
		}
		baseWeights[i] = baseWeight
		importCounts[i] = len(file.Imports())
		isDeclarationFile[i] = file.IsDeclarationFile
	}
	policy := getCheckerAssociationPolicy(totalBaseWeight, declarationBaseWeight, copies)
	if policy.sourceFileWeightMultiplier != 1 {
		for i, declaration := range isDeclarationFile {
			if !declaration {
				baseWeights[i] *= policy.sourceFileWeightMultiplier
			}
		}
	}
	fileWeights := getCheckerAssociationWeights(baseWeights, importCounts)
	adjacentFiles := p.compilerCheckerPool.getImportAdjacency()
	fileOrder := getCheckerAssociationOrder(fileWeights, isDeclarationFile, policy.prioritizeSourceFiles)
	associations := getCheckerAssociationsInOrder(fileWeights, adjacentFiles, fileOrder, copies, policy.balancePenaltyMultiplier)
	owners := make(map[*ast.SourceFile]int, len(checked))
	for i, file := range files {
		owners[file] = associations[i]
	}
	if len(checked) < len(files) {
		some := make(map[*ast.SourceFile]int, len(checked))
		for _, file := range checked {
			some[file] = owners[file]
		}
		return some
	}
	return owners
}

func (p *checkerPool) GetGlobalDiagnostics() []*ast.Diagnostic {
	p.createCheckers()
	return SortAndDeduplicateDiagnostics(slices.Concat(p.checkers[0].GetGlobalDiagnostics(), sharesOf[p].globals))
}

// total is what Go would count with one checker per share.
func (p *Program) total(pick func(counts) int) int {
	pool := p.compilerCheckerPool
	if pool == nil {
		return 0
	}
	pool.createCheckers()
	s := sharesOf[pool]
	return pick(countsOf(pool.checkers[0])) + (max(s.used, s.copies)-1)*pick(s.fresh) + pick(s.added)
}

func (p *Program) SymbolCount() int {
	n := p.fileSymbols() // before the first checker binds the files
	return n + p.total(func(c counts) int { return c.symbols })
}

func (p *Program) TypeCount() int { return p.total(func(c counts) int { return c.types }) }

func (p *Program) InstantiationCount() int {
	return p.total(func(c counts) int { return c.instantiations })
}

// GetSemanticDiagnostics remembers the errors of the whole program. With
// noEmitOnError, Go asks for them twice. Its checkers still know them the second
// time, but here the copies are gone.
func (p *Program) GetSemanticDiagnostics(ctx context.Context, sourceFile *ast.SourceFile) []*ast.Diagnostic {
	if sourceFile != nil {
		return p.collectCheckerDiagnostics(ctx, sourceFile, p.getSemanticDiagnosticsWithChecker)
	}
	s := sharesOf[p.compilerCheckerPool]
	if !s.checked {
		s.errors, s.checked = p.collectCheckerDiagnostics(ctx, nil, p.getSemanticDiagnosticsWithChecker), true
	}
	return slices.Clone(s.errors)
}

func (p *Program) collectCheckerDiagnosticsFromFiles(ctx context.Context, sourceFiles []*ast.SourceFile, collect func(context.Context, *checker.Checker, *ast.SourceFile) []*ast.Diagnostic) [][]*ast.Diagnostic {
	pool := p.compilerCheckerPool
	pool.createCheckers()
	c, s := pool.checkers[0], sharesOf[pool]
	if s.copies > 1 {
		if out, ok := p.collectInCopies(c, s, sourceFiles, func(c *checker.Checker, file *ast.SourceFile) []*ast.Diagnostic {
			return collect(ctx, c, file)
		}); ok {
			return out
		}
		// A copy failed without a word. Doing the work here reports the cause.
	}
	out := make([][]*ast.Diagnostic, len(sourceFiles))
	for i, file := range sourceFiles {
		out[i] = collect(ctx, c, file)
	}
	return out
}

// a reply is what one copy sends back.
type reply struct {
	diagnostics map[int][]*ast.Diagnostic // by place in the list of files, from 1
	globals     []*ast.Diagnostic
	aliases     []*ast.Node
	enums       []*ast.Node // see checker.EnumOrder
	share       int
	added       counts
	own         map[tspath.PathKey][]int // keys of the errors in its files, even if a comment hides them
	elsewhere   []int                    // keys of errors that it found in other files
	early       []int                    // files with one that it found while it checked an earlier file
	writes      checker.Writes
	claims      []claim
	matters     bool // whether other files in this copy could change the errors
}

// a claim is what a copy found out about a declaration. See checker.Claims.
type claim struct {
	about *ast.Node
	yes   bool
	list  []int
}

func (p *Program) collectInCopies(c *checker.Checker, s *shares, sourceFiles []*ast.SourceFile, collect collector) ([][]*ast.Diagnostic, bool) {
	var files []*ast.SourceFile
	for _, file := range sourceFiles {
		if !p.SkipTypeChecking(file, false) {
			files = append(files, file)
		}
	}
	var replies []reply
	ok := false
	if s.wide {
		if owners := p.wideShares(files); owners != nil {
			replies, ok = p.checkInCopies(c, s, owners, true, sourceFiles, collect)
			if ok = ok && !p.orderMatters(replies); ok {
				s.used = manyCopies
			}
		}
	}
	var owners map[*ast.SourceFile]int
	if !ok {
		owners = p.goShares(files, s.copies)
		if replies, ok = p.checkInCopies(c, s, owners, false, sourceFiles, collect); !ok {
			return nil, false
		}
	}
	out := make([][]*ast.Diagnostic, len(sourceFiles))
	for _, r := range replies {
		for i, list := range r.diagnostics {
			out[i-1] = list
		}
		s.globals = append(s.globals, r.globals...)
		pool := p.compilerCheckerPool
		if len(r.enums) > 0 {
			// Go writes a file with the values that its own checker found.
			own, lock := checker.NewChecker(p, nil)
			own.ComputeEnums(r.enums)
			pool.checkers, pool.locks = append(pool.checkers, own), append(pool.locks, lock)
			for file, share := range owners {
				if share == r.share {
					pool.fileAssociations[file] = own
				}
			}
		}
		for _, node := range r.aliases {
			pool.fileAssociations[ast.GetSourceFileOfNode(node)].MarkAliasDeclaration(node)
		}
		s.added.symbols += r.added.symbols
		s.added.types += r.added.types
		s.added.instantiations += r.added.instantiations
	}
	return out, true
}

// orderMatters says whether Go could print something else, because it shares out
// the files in another way. See checker.WatchErrors.
func (p *Program) orderMatters(replies []reply) bool {
	own, lost := map[int]bool{}, NewLost()
	for _, r := range replies {
		for path, list := range r.own {
			lost.Keys[path] = list
			for _, key := range list {
				own[key] = true
			}
		}
		for _, i := range r.early {
			lost.Early[p.files[i-1].PathKey()] = true
		}
		addWrites(lost.Writes, r.writes)
	}
	for _, r := range replies {
		if r.matters || slices.ContainsFunc(r.elsewhere, func(key int) bool { return !own[key] }) {
			return true
		}
	}
	all := Claims{}
	return slices.ContainsFunc(replies, func(r reply) bool { return !all.Add(r.claims) }) || p.CouldLose(lost, nil, nil) != ""
}

type Claims map[*ast.Node]claim

// Add is false if a copy says something else than one before it.
func (all Claims) Add(list []claim) bool {
	for _, c := range list {
		if was, ok := all[c.about]; !ok {
			all[c.about] = c
		} else if was.yes != c.yes || !slices.Equal(was.list, c.list) {
			return false
		}
	}
	return true
}

// ReadBefore is for the claims about a new version of a file. It says whether a
// private member that its class doesn't use now is one that another file read
// before. If so, the old version of the file has the declaration in that claim.
func (all Claims) ReadBefore(list []claim) bool {
	unused := map[string]bool{}
	for _, c := range list {
		if !c.yes && len(c.list) == 0 && privateMember(c.about) != "" {
			unused[privateMember(c.about)] = true
		}
	}
	if len(unused) == 0 {
		return false
	}
	for _, c := range all {
		if c.yes && len(c.list) == 0 && unused[privateMember(c.about)] {
			return true
		}
	}
	return false
}

// Trim leaves out what is only about old versions of files, apart from what
// ReadBefore needs.
func (all Claims) Trim(p *Program) {
	kept := map[string]bool{}
	for node, c := range all {
		if file := ast.GetSourceFileOfNode(node); p.GetSourceFileByPath(file.PathKey()) == file {
			continue
		}
		name := ""
		if c.yes && len(c.list) == 0 {
			name = privateMember(node)
		}
		if name == "" || kept[name] {
			delete(all, node)
		}
		kept[name] = true
	}
}

// privateMember names a member of a class with what is around it, or gives "" for
// any other declaration.
func privateMember(node *ast.Node) string {
	of := node.Parent
	if ast.IsParameterDeclaration(node) && of != nil {
		of = of.Parent // a property that the constructor declares
	}
	if of == nil || !ast.IsClassLike(of) || node.Name() == nil {
		return ""
	}
	text := ast.GetTextOfPropertyName(node.Name())
	for ; of.Parent != nil; of = of.Parent {
		// Two classes with one name can be in different namespaces or functions.
		if name := ast.GetNameOfDeclaration(of); name != nil {
			around, _ := ast.TryGetTextOfPropertyName(name)
			text += "\x00" + around
		}
	}
	return text + "\x00" + string(ast.GetSourceFileOfNode(node).PathKey())
}

func writeClaims(w *ast.ReplyWriter, c *checker.Checker) {
	c.Claims(func(about *ast.Node, yes bool, list []int) { writeClaim(w, about, yes, list) })
	w.Int(0)
}

func writeClaim(w *ast.ReplyWriter, about *ast.Node, yes bool, list []int) {
	w.Node(about)
	if yes {
		w.Int(1)
	} else {
		w.Int(0)
	}
	w.Ints(list)
}

func readClaims(r *ast.ReplyReader) (list []claim) {
	for node := r.Node(); node != nil; node = r.Node() {
		list = append(list, claim{node, r.Int() > 0, r.Ints()})
	}
	return list
}

func addWrites(to, from checker.Writes) {
	for at, when := range from {
		to[at] |= when
	}
}

func writeWrites(w *ast.ReplyWriter, writes checker.Writes) {
	for at, when := range writes {
		w.Node(at)
		w.Int(when)
	}
	w.Int(0)
}

func readWrites(r *ast.ReplyReader) checker.Writes {
	writes := checker.Writes{}
	for node := r.Node(); node != nil; node = r.Node() {
		writes[node] = r.Int()
	}
	return writes
}

// describe puts all that is known about the errors of a file in one text.
func describe(numbers map[*ast.SourceFile]int, list []*ast.Diagnostic, keys []int) string {
	w := &ast.ReplyWriter{Files: numbers}
	w.Diagnostics(list)
	w.Ints(keys)
	return string(w.Bytes)
}

// settle looks closer at what could depend on the order. It checks each file in
// doubt again with a checker of its own, which has to find the same errors.
func (p *Program) settle(c *checker.Checker, s *shares, owners map[*ast.SourceFile]int, doubts map[*ast.SourceFile]string, collect collector) {
	ok := len(doubts) <= mostDoubts && c.VariancesHold()
	for _, file := range p.files {
		if was, doubt := doubts[file]; doubt && ok {
			alone, _ := checker.NewChecker(p, nil)
			alone.WatchErrors(file, owners)
			list := collect(alone, file)
			ok = describe(s.numbers, list, s.keysIn(alone, file)) == was
		}
	}
	if !ok || !c.ConstraintsHold() || checker.OrderMatters() {
		panic("this ends all of the copies")
	}
}

// nobodyImports says whether a file is a module that has no effect on others.
func (p *Program) nobodyImports(file *ast.SourceFile) bool {
	if !ast.IsExternalModule(file) || len(file.ModuleAugmentations) > 0 {
		return false
	}
	for _, imports := range p.resolvedModules {
		for _, resolved := range imports {
			if resolved != nil && resolved.IsResolved() && p.GetSourceFileForResolvedModule(resolved) == file {
				return false
			}
		}
	}
	return true
}

// With more files in doubt than this in one copy, checking all of them again
// takes longer than Go's own way to share out the files.
const mostDoubts = 8

func (s *shares) keysIn(c *checker.Checker, file *ast.SourceFile) (keys []int) {
	for _, d := range c.FoundIn(file) {
		keys = append(keys, s.errorKey(d))
	}
	return keys
}

// errorKey is a number that stands for an error. It must be the same in all
// copies. CouldLose needs the highest bits, which have its position, and the lowest
// one.
func (s *shares) errorKey(d *ast.Diagnostic) int { return errorKey(d, s.numbers[d.File()]) }

func errorKey(d *ast.Diagnostic, file int) int {
	h := uint64(14695981039346656037)
	number := func(n int) { h = (h ^ uint64(n)) * 1099511628211 }
	number(file)
	number(d.Pos())
	number(d.End())
	for _, b := range []byte(d.String()) {
		number(int(b))
	}
	number(int(h >> 32))
	return d.Pos()<<33 | int(h>>32)<<1 | keptForLast(d)
}

// checkInCopies gives up as soon as the order matters, if fussy is set. Otherwise
// it only fails if a copy does.
func (p *Program) checkInCopies(c *checker.Checker, s *shares, owners map[*ast.SourceFile]int, fussy bool, sourceFiles []*ast.SourceFile, collect collector) ([]reply, bool) {
	var busy []int
	for _, file := range sourceFiles {
		if me, ok := owners[file]; ok && !slices.Contains(busy, me) {
			busy = append(busy, me)
		}
	}
	replies, ok := slop.Copies(len(busy), func(k int) string {
		before := countsOf(c)
		checker.StartAliasMarks()
		w := &ast.ReplyWriter{Files: s.numbers}
		own := map[*ast.SourceFile][]int{}
		doubts := map[*ast.SourceFile]string{}
		checker.NobodyImports = p.nobodyImports
		for i, file := range sourceFiles {
			if me, ok := owners[file]; ok && me == busy[k] {
				c.WatchErrors(file, owners)
				list := collect(c, file)
				if len(list) > 0 {
					w.Int(i + 1)
					w.Diagnostics(list)
				}
				keys := s.keysIn(c, file)
				if len(keys) > 0 {
					own[file] = keys
				}
				if fussy && c.FileInDoubt() {
					doubts[file] = describe(s.numbers, list, keys)
				}
				if fussy && checker.OrderMatters() {
					panic("this ends all of the copies")
				}
			}
		}
		w.Int(0)
		// This comes before settle, which makes more checkers whose claims don't count.
		writeClaims(w, c)
		if fussy {
			p.settle(c, s, owners, doubts, collect)
		}
		w.Diagnostics(c.GetGlobalDiagnostics())
		if !p.Options().NoEmit.IsTrue() {
			// Go writes a file with the checker that checked it, so marks that
			// this copy made in other files do not count.
			for _, node := range checker.TakeAliasMarks() {
				if me, ok := owners[ast.GetSourceFileOfNode(node)]; ok && me == busy[k] {
					w.Node(node)
				}
			}
		}
		w.Int(0)
		if !p.Options().NoEmit.IsTrue() {
			for _, node := range checker.EnumOrder() {
				w.Node(node)
			}
		}
		w.Int(0)
		after := countsOf(c)
		w.Int(after.symbols - before.symbols)
		w.Int(after.types - before.types)
		w.Int(after.instantiations - before.instantiations)
		for file, keys := range own {
			w.Int(s.numbers[file])
			w.Ints(keys)
		}
		w.Int(0)
		var elsewhere []int
		for _, d := range checker.FoundElsewhere() {
			elsewhere = append(elsewhere, s.errorKey(d))
		}
		w.Ints(elsewhere)
		var early []int
		for in, file := range checker.FoundEarly() {
			if s.numbers[file] < s.numbers[in] {
				early = append(early, s.numbers[in])
			}
		}
		w.Ints(early)
		writeWrites(w, checker.FoundWrites())
		if checker.OrderMatters() {
			w.Int(1)
		} else {
			w.Int(0)
		}
		return string(w.Bytes)
	})
	if !ok {
		return nil, false
	}
	out := make([]reply, len(replies))
	for k, text := range replies {
		r, to := &ast.ReplyReader{Reply: text, Files: p.files}, &out[k]
		to.diagnostics = map[int][]*ast.Diagnostic{}
		for i := r.Int(); i > 0; i = r.Int() {
			to.diagnostics[i] = r.Diagnostics()
		}
		to.claims = readClaims(r)
		to.globals = r.Diagnostics()
		for node := r.Node(); node != nil; node = r.Node() {
			to.aliases = append(to.aliases, node)
		}
		for node := r.Node(); node != nil; node = r.Node() {
			to.enums = append(to.enums, node)
		}
		to.share = busy[k]
		to.added = counts{r.Int(), r.Int(), r.Int()}
		to.own = map[tspath.PathKey][]int{}
		for i := r.Int(); i > 0; i = r.Int() {
			to.own[p.files[i-1].PathKey()] = r.Ints()
		}
		to.elsewhere, to.early, to.writes = r.Ints(), r.Ints(), readWrites(r)
		to.matters = r.Int() > 0
	}
	return out, true
}
