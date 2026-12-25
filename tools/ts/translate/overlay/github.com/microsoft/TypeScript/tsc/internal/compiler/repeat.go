package compiler

import (
	"context"
	"maps"
	"slices"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/checker"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
	"slop"
)

// A program that is saved for the next run must not hold what checking works
// out, which is several times as large. So every checker lives in a copy of the
// program, and only its results come back.

// Found is what checking some files gives.
type Found struct {
	Errors  map[*ast.SourceFile][]*ast.Diagnostic
	Keys    map[tspath.PathKey][]int // the errors in each file, even if a comment hides them
	Globals []*ast.Diagnostic        // that a new checker reports about no file
	// Settled is false if the files that were checked together could have changed
	// the errors. See checker.WatchErrors.
	Settled bool
	Claims  []claim // about declarations that these files need
}

// A Watch looks after the files that one copy checks.
type Watch struct {
	program *Program
	numbers map[*ast.SourceFile]int
	checked map[*ast.SourceFile]int
	keys    map[int][]int // by the number of the file
	doubts  map[*ast.SourceFile]string
}

// Watch starts to watch everything that this copy's checker does.
func (p *Program) Watch(numbers map[*ast.SourceFile]int) *Watch {
	w := &Watch{p, numbers, make(map[*ast.SourceFile]int, len(p.files)), map[int][]int{}, map[*ast.SourceFile]string{}}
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
	list, keys := w.check(ctx, c, file)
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
	if len(w.doubts) > mostDoubts || !w.program.ownChecker().VariancesHold() {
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

// Write adds what the copy noticed to its reply, for Settled.
func (w *Watch) Write(ctx context.Context, to *ast.ReplyWriter) {
	// The other checkers that settle makes don't belong in this list.
	writeClaims(to, w.program.ownChecker())
	settled := w.settle(ctx)
	for file := 1; file <= len(w.numbers); file++ {
		if keys, ok := w.keys[file]; ok {
			to.Int(file)
			to.Ints(keys)
		}
	}
	to.Int(0)
	for _, d := range checker.FoundElsewhere() {
		to.Int(w.numbers[d.File()])
		to.Int(errorKey(d, 0))
	}
	to.Int(0)
	if settled {
		to.Int(1)
	} else {
		to.Int(0)
	}
}

// Settled reads what Write wrote. It adds the keys of the errors in each file to
// keys. The result gives the keys of errors that this copy found in other files.
func (p *Program) Settled(r *ast.ReplyReader, keys map[tspath.PathKey][]int) (elsewhere map[tspath.PathKey][]int, claims []claim, settled bool) {
	claims = readClaims(r)
	for i := r.Int(); i > 0; i = r.Int() {
		keys[p.files[i-1].PathKey()] = r.Ints()
	}
	elsewhere = map[tspath.PathKey][]int{}
	for i := r.Int(); i > 0; i = r.Int() {
		path := p.files[i-1].PathKey()
		elsewhere[path] = append(elsewhere[path], r.Int())
	}
	return elsewhere, claims, r.Int() == 1
}

// Agree says whether every error that a copy found in another file is one that
// the file has by itself. For each file, the first map that has it counts.
func Agree(elsewhere map[tspath.PathKey][]int, keys ...map[tspath.PathKey][]int) bool {
	for path, list := range elsewhere {
		var own []int
		for _, m := range keys {
			if found, ok := m[path]; ok {
				own = found
				break
			}
		}
		for _, key := range list {
			if !slices.Contains(own, key) {
				return false
			}
		}
	}
	return true
}

// CheckInCopies checks files as --checkers asks for, or in more copies if that
// can't change the errors. In each copy, more can add to the reply about that
// copy's files, and read takes it out again. known has the keys of errors in the
// files that aren't checked again, the latest first.
func (p *Program) CheckInCopies(ctx context.Context, files []*ast.SourceFile, known []map[tspath.PathKey][]int, more func(*ast.ReplyWriter, []*ast.SourceFile), read func(*ast.ReplyReader)) (*Found, bool) {
	if len(files) == 0 {
		return &Found{Settled: true}, true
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
			if out, ok := p.checkShares(ctx, checked, others, owners, manyCopies, known, more, read); !ok || out.Settled {
				return out, ok
			}
		}
	}
	var owners map[*ast.SourceFile]int
	if s.copies > 1 {
		owners = p.goShares(checked, s.copies)
	}
	return p.checkShares(ctx, checked, others, owners, s.copies, known, more, read)
}

func (p *Program) checkShares(ctx context.Context, checked, others []*ast.SourceFile, owners map[*ast.SourceFile]int, copies int, known []map[tspath.PathKey][]int, more func(*ast.ReplyWriter, []*ast.SourceFile), read func(*ast.ReplyReader)) (*Found, bool) {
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
	out := &Found{Errors: make(map[*ast.SourceFile][]*ast.Diagnostic, len(checked)), Keys: map[tspath.PathKey][]int{}, Settled: true}
	var elsewhere []map[tspath.PathKey][]int
	agreed := Claims{}
	for _, reply := range replies {
		r := &ast.ReplyReader{Reply: reply, Files: p.files}
		out.Globals = r.Diagnostics()
		for i := r.Int(); i > 0; i = r.Int() {
			out.Errors[p.files[i-1]] = r.Diagnostics()
		}
		found, list, settled := p.Settled(r, out.Keys)
		elsewhere = append(elsewhere, found)
		out.Claims = append(out.Claims, list...)
		out.Settled = out.Settled && settled && agreed.Add(list)
		if read != nil {
			read(r)
		}
		slop.Asked = append(slop.Asked, r.Text()...)
	}
	for _, found := range elsewhere {
		out.Settled = out.Settled && Agree(found, append([]map[tspath.PathKey][]int{out.Keys}, known...)...)
	}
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

// Alone makes this copy do all of the work until the result is called.
func (p *Program) Alone() func() {
	s := sharesOf[p.compilerCheckerPool]
	copies := s.copies
	s.copies = 1
	return func() { s.copies = copies }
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
