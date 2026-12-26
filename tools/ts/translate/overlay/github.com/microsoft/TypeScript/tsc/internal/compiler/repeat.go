package compiler

import (
	"context"
	"maps"
	"slices"
	"strings"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/checker"
	"github.com/microsoft/TypeScript/tsc/internal/core"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
	"slop"
)

// A program that is saved for the next run must not hold what checking works
// out, which is several times as large. So every checker lives in a copy of the
// program, and only its results come back.

// Noted is what some copies noticed about the files that they checked.
type Noted struct {
	Lost
	Work map[tspath.PathKey]int // what each file took, counted in types that the checker instantiated
	// Settled is false if the files that were checked together could have changed
	// the errors. See checker.WatchErrors.
	Settled   bool
	Claims    []claim                  // about declarations that these files need
	elsewhere map[tspath.PathKey][]int // errors that a copy found in a file that wasn't its turn
}

func NewNoted() *Noted {
	return &Noted{Lost: NewLost(), Work: map[tspath.PathKey]int{}, Settled: true, elsewhere: map[tspath.PathKey][]int{}}
}

// Found is what checking some files gives.
type Found struct {
	*Noted
	Errors  map[*ast.SourceFile][]*ast.Diagnostic
	Globals []*ast.Diagnostic // that a new checker reports about no file
}

// A Watch looks after the files that one copy checks.
type Watch struct {
	program *Program
	numbers map[*ast.SourceFile]int
	checked map[*ast.SourceFile]int
	keys    map[int][]int // by the number of the file
	work    map[int]int
	doubts  map[*ast.SourceFile]string
	told    map[int]bool // files that the copy behind this one writes about
	AnyWay  bool         // the files aren't checked in the order of the program
	Others  *Noted       // from copies of this copy
}

// Watch starts to watch everything that this copy's checker does.
func (p *Program) Watch(numbers map[*ast.SourceFile]int) *Watch {
	w := &Watch{program: p, numbers: numbers, checked: make(map[*ast.SourceFile]int, len(p.files)), keys: map[int][]int{}, work: map[int]int{},
		doubts: map[*ast.SourceFile]string{}, told: map[int]bool{}, Others: NewNoted()}
	checker.NobodyImports = p.nobodyImports
	for _, file := range p.files {
		if !p.SkipTypeChecking(file, false) {
			w.checked[file] = 0
		}
	}
	p.ownChecker().WatchErrors(nil, w.checked)
	return w
}

// ownChecker is the one checker of this copy.
func (p *Program) ownChecker() *checker.Checker {
	p.compilerCheckerPool.createChecker()
	return p.compilerCheckerPool.checkers[0]
}

// Work is how much this copy's checker has done, counted as in Noted.
func (w *Watch) Work() int { return int(w.program.ownChecker().TotalInstantiationCount) }

// Split starts a copy of this copy, which has all types that this one has met. It
// writes only about the files that it checks itself.
func (w *Watch) Split() {
	for file := range w.keys {
		w.told[file] = true
	}
	w.doubts, w.Others = map[*ast.SourceFile]string{}, NewNoted()
}

// Pause runs f without watching, for a checker of another program.
func (w *Watch) Pause(f func()) {
	c := w.program.ownChecker()
	c.WatchErrors(nil, nil)
	f()
	c.WatchErrors(nil, w.checked)
}

// Check checks one file with this copy's own checker.
func (w *Watch) Check(ctx context.Context, file *ast.SourceFile) []*ast.Diagnostic {
	c := w.program.ownChecker()
	before := c.TotalInstantiationCount
	list, keys := w.check(ctx, c, file)
	w.work[w.numbers[file]] = int(c.TotalInstantiationCount - before)
	if c.FileInDoubt() && len(w.keys) > 0 {
		w.doubts[file] = describe(w.numbers, list, keys)
	}
	w.keys[w.numbers[file]] = keys
	return list
}

func (w *Watch) check(ctx context.Context, c *checker.Checker, file *ast.SourceFile) ([]*ast.Diagnostic, []int) {
	c.WatchErrors(file, w.checked)
	list := filterAndSortDiagnostics(w.program.getBindAndCheckDiagnosticsWithChecker(ctx, c, file, true /*includeDeferredGlobals*/))
	keys := []int{}
	for _, d := range c.FoundIn(file) {
		keys = append(keys, errorKey(d, 0))
	}
	return list, keys
}

// settle looks closer at what could depend on the order, like Program.settle.
func (w *Watch) settle(ctx context.Context) bool {
	if c := w.program.ownChecker(); len(w.doubts) > mostDoubts || !c.VariancesHold() {
		return false
	}
	for file, was := range w.doubts {
		alone, _ := checker.NewChecker(w.program, nil)
		list, keys := w.check(ctx, alone, file)
		if describe(w.numbers, list, keys) != was {
			return false
		}
	}
	return w.program.ownChecker().ConstraintsHold() && !checker.OrderMatters()
}

// Write adds what the copy and its own copies noticed to its reply, for Read.
func (w *Watch) Write(ctx context.Context, to *ast.ReplyWriter) {
	for _, one := range w.Others.Claims {
		writeClaim(to, one.about, one.yes, one.list)
	}
	// This comes before settle, which makes more checkers whose claims don't count.
	writeClaims(to, w.program.ownChecker())
	settled := w.settle(ctx) && w.Others.Settled
	for i, file := range w.program.files {
		keys, ok := w.keys[i+1]
		work := w.work[i+1]
		if !ok || w.told[i+1] {
			keys, ok = w.Others.Keys[file.PathKey()]
			work = w.Others.Work[file.PathKey()]
		}
		if ok {
			to.Int(i + 1)
			to.Int(work)
			to.Ints(keys)
		}
	}
	to.Int(0)
	for in, file := range checker.FoundEarly() {
		if w.AnyWay || w.numbers[file] < w.numbers[in] {
			to.Int(w.numbers[in])
		}
	}
	for path := range w.Others.Early {
		to.Int(w.numbers[w.program.filesByPath[path]])
	}
	to.Int(0)
	addWrites(w.Others.Writes, checker.FoundWrites())
	writeWrites(to, w.Others.Writes)
	for _, d := range checker.FoundElsewhere() {
		to.Int(w.numbers[d.File()])
		to.Int(errorKey(d, 0))
	}
	for path, keys := range w.Others.elsewhere {
		for _, key := range keys {
			to.Int(w.numbers[w.program.filesByPath[path]])
			to.Int(key)
		}
	}
	to.Int(0)
	if settled {
		to.Int(1)
	} else {
		to.Int(0)
	}
}

// Read adds what Write wrote.
func (n *Noted) Read(p *Program, r *ast.ReplyReader) {
	n.Claims = append(n.Claims, readClaims(r)...)
	for i := r.Int(); i > 0; i = r.Int() {
		path := p.files[i-1].PathKey()
		n.Work[path] = r.Int()
		n.Keys[path] = r.Ints()
	}
	for i := r.Int(); i > 0; i = r.Int() {
		n.Early[p.files[i-1].PathKey()] = true
	}
	addWrites(n.Writes, readWrites(r))
	for i := r.Int(); i > 0; i = r.Int() {
		path := p.files[i-1].PathKey()
		n.elsewhere[path] = append(n.elsewhere[path], r.Int())
	}
	n.Settled = r.Int() == 1 && n.Settled
}

// Agree says whether every error that a copy found in another file is one that
// the file has by itself, and whether the copies say the same about everything.
// known has the errors of files that weren't checked now.
func (n *Noted) Agree(known map[tspath.PathKey][]int, claims Claims) bool {
	for path, list := range n.elsewhere {
		own, ok := n.Keys[path]
		if !ok {
			own = known[path]
		}
		for _, key := range list {
			if !slices.Contains(own, key) {
				return false
			}
		}
	}
	return claims.Add(n.Claims)
}

// CheckInCopies checks files as --checkers asks for, or in more copies if that
// can't change the errors. In each copy, more can add to the reply about that
// copy's files, and read takes it out again. known has the keys of errors in the
// files that aren't checked again. The caller asks CouldLose then.
func (p *Program) CheckInCopies(ctx context.Context, files []*ast.SourceFile, known map[tspath.PathKey][]int, more func(*ast.ReplyWriter, []*ast.SourceFile), read func(*ast.ReplyReader)) (*Found, bool) {
	if len(files) == 0 {
		return &Found{Noted: NewNoted()}, true
	}
	s := sharesOf[p.compilerCheckerPool]
	var checked, others []*ast.SourceFile
	for _, file := range files {
		if p.SkipTypeChecking(file, false) {
			others = append(others, file)
		} else {
			checked = append(checked, file)
		}
	}
	if s.wide {
		if owners := p.wideShares(checked); owners != nil {
			if out, ok := p.checkShares(ctx, checked, others, owners, manyCopies, known, more, read); !ok || out.Settled && (known != nil || p.CouldLose(out.Lost, nil, nil) == "") {
				return out, ok
			}
		}
	}
	var owners map[*ast.SourceFile]int
	if s.copies > 1 {
		owners = p.goShares(checked, s.copies)
	}
	out, ok := p.checkShares(ctx, checked, others, owners, s.copies, known, more, read)
	if ok && out.Settled && known == nil && p.CouldLose(out.Lost, nil, nil) != "" {
		out.Settled = false
	}
	return out, ok
}

func (p *Program) checkShares(ctx context.Context, checked, others []*ast.SourceFile, owners map[*ast.SourceFile]int, copies int, known map[tspath.PathKey][]int, more func(*ast.ReplyWriter, []*ast.SourceFile), read func(*ast.ReplyReader)) (*Found, bool) {
	numbers := p.FileNumbers()
	shares := make([][]*ast.SourceFile, copies)
	for _, file := range checked {
		shares[owners[file]] = append(shares[owners[file]], file)
	}
	// The other files need no check, but more may want something from them.
	for i, file := range others {
		shares[i%copies] = append(shares[i%copies], file)
	}
	shares = slices.DeleteFunc(shares, func(share []*ast.SourceFile) bool { return len(share) == 0 })
	replies, ok := slop.Copies(len(shares), func(k int) string {
		asked := len(slop.Asked)
		w := &ast.ReplyWriter{Files: numbers}
		w.Diagnostics(p.NewGlobalDiagnostics())
		watch := p.Watch(numbers)
		watch.AnyWay = known != nil // The rest was checked before.
		for _, file := range shares[k] {
			if list := watch.Check(ctx, file); len(list) > 0 {
				w.Int(numbers[file])
				w.Diagnostics(list)
			}
		}
		w.Int(0)
		watch.Write(ctx, w)
		if more != nil {
			more(w, shares[k])
		}
		w.Text(string(slop.Asked[asked:]))
		return string(w.Bytes)
	})
	if !ok {
		return nil, false
	}
	out := &Found{Noted: NewNoted(), Errors: make(map[*ast.SourceFile][]*ast.Diagnostic, len(checked))}
	for _, reply := range replies {
		r := &ast.ReplyReader{Reply: reply, Files: p.files}
		out.Globals = r.Diagnostics()
		for i := r.Int(); i > 0; i = r.Int() {
			out.Errors[p.files[i-1]] = r.Diagnostics()
		}
		out.Read(p, r)
		if read != nil {
			read(r)
		}
		slop.Asked = append(slop.Asked, r.Text()...)
	}
	out.Settled = out.Settled && out.Agree(known, Claims{})
	return out, true
}

// NewGlobalDiagnostics are the errors of a new checker.
func (p *Program) NewGlobalDiagnostics() []*ast.Diagnostic {
	return p.ownChecker().GetGlobalDiagnostics()
}

// WrongFromTheStart lists the files that have an error before any of them is
// checked, because declarations in two files don't go together.
func (p *Program) WrongFromTheStart() (files []*ast.SourceFile) {
	c := p.ownChecker()
	for _, file := range p.files {
		if len(c.FoundIn(file)) > 0 {
			files = append(files, file)
		}
	}
	return files
}

// Copies is how many copies can check files at the same time.
func (p *Program) Copies() int {
	s := sharesOf[p.compilerCheckerPool]
	if s.wide {
		return manyCopies
	}
	return s.copies
}

// LeadsElsewhere says whether a name that a file has in both programs, such as
// "./a", stands for another file now, or for one in only one of them.
func (p *Program) LeadsElsewhere(old *Program, path tspath.PathKey) bool {
	for name, to := range p.resolvedModules[path] {
		was, ok := old.resolvedModules[path][name]
		if !ok || was == to {
			continue
		} else if was == nil || to == nil {
			return true
		} else if was.ResolvedFileName != to.ResolvedFileName || was.AlternateResult != to.AlternateResult || was.Extension != to.Extension {
			return true
		}
	}
	for name, to := range p.typeResolutionsInFile[path] {
		was, ok := old.typeResolutionsInFile[path][name]
		if ok && was != to && (was == nil || to == nil || was.ResolvedFileName != to.ResolvedFileName) {
			return true
		}
	}
	return false
}

// Alone makes this copy do all of the work until the result is called.
func (p *Program) Alone() func() {
	s := sharesOf[p.compilerCheckerPool]
	copies := s.copies
	s.copies = 1
	return func() { s.copies = copies }
}

// sameStatements permits keeping the original tree, including every diagnostic
// position and every link to a node in it. Only plain comment lines and white
// space after the last statement can differ. A directive, a new parse error, or
// even a different weight in Go's distribution of files needs the usual check.
func sameStatements(a, b *ast.SourceFile) bool {
	if a.Text() == b.Text() {
		return true
	}
	if a.ScriptKind != core.ScriptKindTS && a.ScriptKind != core.ScriptKindTSX ||
		len(a.Diagnostics()) != 0 || len(b.Diagnostics()) != 0 ||
		a.NodeCount != b.NodeCount || len(a.Statements.Nodes) == 0 || len(a.Statements.Nodes) != len(b.Statements.Nodes) ||
		getCheckerAssociationBaseWeight(a.NodeCount, len(a.Text())) != getCheckerAssociationBaseWeight(b.NodeCount, len(b.Text())) {
		return false
	}
	last := len(a.Statements.Nodes) - 1
	end := a.Statements.Nodes[last].End()
	if end != b.Statements.Nodes[last].End() || a.Text()[:end] != b.Text()[:end] {
		return false
	}
	plain := func(tail string) bool {
		first, rest, _ := strings.Cut(tail, "\n")
		if strings.Trim(first, " \t\r") != "" {
			return false
		}
		for line := range strings.SplitSeq(rest, "\n") {
			line = strings.Trim(line, " \t\r")
			if line != "" && (!strings.HasPrefix(line, "//") || strings.HasPrefix(line, "///") ||
				strings.ContainsAny(line, "@\r\u2028\u2029")) {
				return false
			}
		}
		return true
	}
	return plain(a.Text()[end:]) && plain(b.Text()[end:])
}

// ReplaceFile is ReuseProgram for a program without content mappers. It also
// takes a file that imports the JSX runtime by itself, as long as the import is
// still the same one. Go loads the whole program again for that.
func (p *Program) ReplaceFile(path tspath.PathKey, host CompilerHost) (*Program, bool) {
	old := p.filesByPath[path]
	if old == nil || old.ContentMapper() != "" || p.moduleResolutionError != nil {
		return nil, false
	}
	file := host.GetSourceFile(old.ParseOptions())
	_, redirected := p.redirectFilesByPath[path]
	_, target := p.redirectTargetsMap[path]
	if redirected || target || !p.canReplaceFileInProgram(old, file) ||
		p.importHelpersImportSpecifiers[path] != nil || p.needsImportHelpersImportSpecifier(file) {
		return nil, false
	}
	jsx, reference := p.jsxRuntimeImportSpecifiers[path], p.jsxRuntimeImportSpecifier(file)
	if jsx == nil && reference != "" || jsx != nil && jsx.moduleReference != reference {
		return nil, false
	}
	if !p.Options().Pretty.IsTrue() && sameStatements(old, file) {
		return p, true
	}
	result := &Program{
		opts:                           p.opts,
		hosts:                          ProgramHosts{Host: host},
		resolutionData:                 p.resolutionData.Clone(),
		caseSensitivity:                p.caseSensitivity,
		processedFiles:                 p.processedFiles,
		usesUriStyleNodeCoreModules:    p.usesUriStyleNodeCoreModules,
		programDiagnostics:             p.programDiagnostics,
		hasEmitBlockingDiagnostics:     p.hasEmitBlockingDiagnostics,
		contentMapperOptionDiagnostics: p.contentMapperOptionDiagnostics,
	}
	result.knownSymlinks.tryReuse(&p.knownSymlinks)
	result.files = slices.Clone(p.files)
	result.files[slices.Index(p.files, old)] = file
	result.filesByPath = maps.Clone(p.filesByPath)
	result.filesByPath[path] = file
	if jsx != nil {
		factory := ast.NodeFactory{}
		specifier := factory.NewStringLiteral(reference, ast.TokenFlagsNone)
		declaration := factory.NewImportDeclaration(nil, nil, specifier, nil)
		specifier.Parent = declaration
		declaration.Parent = file.AsNode()
		result.jsxRuntimeImportSpecifiers = maps.Clone(p.jsxRuntimeImportSpecifiers)
		result.jsxRuntimeImportSpecifiers[path] = &jsxRuntimeImportSpecifier{reference, specifier}
	}
	result.initCheckerPool(nil)
	return result, true
}
