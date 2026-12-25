package compiler

import (
	"context"
	"slices"
	"sync"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/checker"
	"github.com/microsoft/TypeScript/tsc/internal/tracing"
	"slop"
)

// Go gives each thread a checker of its own. Here each copy of the program gets
// one. The parent makes a checker, every copy starts from it and checks its share
// of the files, and the parent collects what the copies report. The parent's own
// checker stays as it was apart from marks on used imports, which writing
// JavaScript needs.
type shares struct {
	copies  int
	owners  map[*ast.SourceFile]int
	numbers map[*ast.SourceFile]int
	globals []*ast.Diagnostic
	fresh   counts // of a new checker
	added   counts // by all copies
}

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
	pool := &checkerPool{
		program:  program,
		checkers: make([]*checker.Checker, 1),
		locks:    make([]*sync.Mutex, 1),
		tracing:  tr,
	}
	sharesOf[pool] = &shares{copies: max(min(copies, len(program.files), 256), 1)}
	return pool
}

func (p *checkerPool) createCheckers() {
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
		if s.copies == 1 {
			return
		}
		// The rest is Go's own way to share out the files.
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
		policy := getCheckerAssociationPolicy(totalBaseWeight, declarationBaseWeight, s.copies)
		if policy.sourceFileWeightMultiplier != 1 {
			for i, declaration := range isDeclarationFile {
				if !declaration {
					baseWeights[i] *= policy.sourceFileWeightMultiplier
				}
			}
		}
		fileWeights := getCheckerAssociationWeights(baseWeights, importCounts)
		adjacentFiles := p.getImportAdjacency()
		fileOrder := getCheckerAssociationOrder(fileWeights, isDeclarationFile, policy.prioritizeSourceFiles)
		associations := getCheckerAssociationsInOrder(fileWeights, adjacentFiles, fileOrder, s.copies, policy.balancePenaltyMultiplier)
		s.owners = make(map[*ast.SourceFile]int, len(files))
		s.numbers = make(map[*ast.SourceFile]int, len(files))
		for i, file := range files {
			s.owners[file] = associations[i]
			s.numbers[file] = i + 1
		}
	})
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
	return pick(countsOf(pool.checkers[0])) + (s.copies-1)*pick(s.fresh) + pick(s.added)
}

func (p *Program) SymbolCount() int {
	n := p.fileSymbols() // before the first checker binds the files
	return n + p.total(func(c counts) int { return c.symbols })
}

func (p *Program) TypeCount() int { return p.total(func(c counts) int { return c.types }) }

func (p *Program) InstantiationCount() int {
	return p.total(func(c counts) int { return c.instantiations })
}

func (p *Program) collectCheckerDiagnosticsFromFiles(ctx context.Context, sourceFiles []*ast.SourceFile, collect func(context.Context, *checker.Checker, *ast.SourceFile) []*ast.Diagnostic) [][]*ast.Diagnostic {
	pool := p.compilerCheckerPool
	pool.createCheckers()
	c, s := pool.checkers[0], sharesOf[pool]
	if s.copies > 1 {
		if out, ok := p.collectInCopies(c, s, sourceFiles, func(file *ast.SourceFile) []*ast.Diagnostic { return collect(ctx, c, file) }); ok {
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

func (p *Program) collectInCopies(c *checker.Checker, s *shares, sourceFiles []*ast.SourceFile, collect func(*ast.SourceFile) []*ast.Diagnostic) ([][]*ast.Diagnostic, bool) {
	var busy []int
	for _, file := range sourceFiles {
		if me := s.owners[file]; !slices.Contains(busy, me) {
			busy = append(busy, me)
		}
	}
	replies, ok := slop.Copies(len(busy), func(k int) string {
		before := countsOf(c)
		checker.StartAliasMarks()
		w := &ast.ReplyWriter{Files: s.numbers}
		for i, file := range sourceFiles {
			if s.owners[file] == busy[k] {
				if list := collect(file); len(list) > 0 {
					w.Int(i + 1)
					w.Diagnostics(list)
				}
			}
		}
		w.Int(0)
		w.Diagnostics(c.GetGlobalDiagnostics())
		// Go writes a file with the checker that checked it, so marks that
		// this copy made in other files do not count.
		for _, node := range checker.TakeAliasMarks() {
			if s.owners[ast.GetSourceFileOfNode(node)] == busy[k] {
				w.Node(node)
			}
		}
		w.Int(0)
		after := countsOf(c)
		w.Int(after.symbols - before.symbols)
		w.Int(after.types - before.types)
		w.Int(after.instantiations - before.instantiations)
		return string(w.Bytes)
	})
	if !ok {
		return nil, false
	}
	out := make([][]*ast.Diagnostic, len(sourceFiles))
	for _, reply := range replies {
		r := &ast.ReplyReader{Reply: reply, Files: p.files}
		for i := r.Int(); i > 0; i = r.Int() {
			out[i-1] = r.Diagnostics()
		}
		s.globals = append(s.globals, r.Diagnostics()...)
		for node := r.Node(); node != nil; node = r.Node() {
			c.MarkAliasDeclaration(node)
		}
		s.added.symbols += r.Int()
		s.added.types += r.Int()
		s.added.instantiations += r.Int()
	}
	return out, true
}
