package compiler

import (
	"bytes"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/binder"
	"github.com/microsoft/TypeScript/tsc/internal/core"
	"github.com/microsoft/TypeScript/tsc/internal/module"
	"github.com/microsoft/TypeScript/tsc/internal/packagejson"
	"github.com/microsoft/TypeScript/tsc/internal/tracing"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
	"slop"
)

// Go gives each thread the next file to load. Here copies of the program load
// all files that they can find, as each file leads to others, and bind them. All
// of that ends up in the memory of the caller. Then the caller walks through the
// files in the order that --singleThreaded has in Go. Instead of loading a file,
// it takes the one from the copies. What it can't use, it loads itself, so the
// copies only have to be right about most of the work.
const loaders = 8

// fewFiles load sooner than copies start, when those of the language itself are
// there already.
const fewFiles = 16

// board is what the copies tell each other. They change the numbers with
// slop.Add and slop.Claim only.
type board struct {
	files int   // files that have a task
	names []int // a table of these files by the number of their name
	next  int   // tasks taken
	last  int   // tasks added, or allDone
	busy  int   // tasks that could still lead to others
	clash int   // files that only the caller can load
	ready []int
	tasks []*parseTask

	found    [][]*parseTask // by copy
	packages []*packagejson.InfoCache
	asked    [][]byte // for a program that will be saved
}

const allDone = 1 << 40

// newBoard has room for many more files than the program starts with. The caller
// loads those that don't fit.
func newBoard(files int) *board {
	size := 1 << 17
	for size < files*2 {
		size *= 2
	}
	return &board{
		names:    make([]int, size*2),
		ready:    make([]int, size),
		tasks:    make([]*parseTask, size),
		found:    make([][]*parseTask, loaders),
		packages: make([]*packagejson.InfoCache, loaders),
		asked:    make([][]byte, loaders),
	}
}

// claim says whether this task is the first one for its file.
func (b *board) claim(t *parseTask) bool {
	// The caller has to see how deep the others are, or why a lookup failed.
	if t.failedLookup || t.elideOnDepth || t.isContentMapperSupplemental || t.file != nil || t.path == "" ||
		slop.Add(&b.files, 0) >= len(b.tasks)-loaders {
		return false
	}
	name := int(slop.TextID(t.normalizedFilePath.AsString())) * 2
	if t.libFile != nil {
		name++
	}
	for i := name / 2 * 40503; ; i++ {
		had := &b.names[i&(len(b.names)-1)]
		if slop.Claim(had, name) {
			slop.Add(&b.files, 1)
			slop.Add(&b.busy, 1)
			return true
		}
		switch slop.Add(had, 0) ^ name {
		case 0:
			return false
		case 1:
			// This is a library file and an ordinary one too. Only as an ordinary
			// one does it look for a package.json file, and the caller has to find
			// out which of the two counts.
			slop.Add(&b.clash, 1)
			return false
		}
	}
}

func (b *board) add(t *parseTask) {
	i := slop.Add(&b.last, 1)
	b.tasks[i] = t
	slop.Add(&b.ready[i], 1)
}

func (b *board) take() *parseTask {
	i := slop.Add(&b.next, 1)
	for last := slop.Wait(&b.last, -1); last <= i; {
		last = slop.Wait(&b.last, last)
	}
	if slop.Add(&b.last, 0) >= allDone {
		return nil // Every task has been taken, and this is none of them.
	}
	for slop.Wait(&b.ready[i], 0) == 0 {
	}
	return b.tasks[i]
}

func (b *board) work(loader *fileLoader, me int) {
	var found []*parseTask
	asked := len(slop.Asked)
	for t := b.take(); t != nil; {
		// Another copy made this task, and its own fields are not ready for that.
		c := &parseTask{
			normalizedFilePath:          t.normalizedFilePath,
			path:                        t.path,
			libFile:                     t.libFile,
			isForAutomaticTypeDirective: t.isForAutomaticTypeDirective,
			includeReason:               t.includeReason,
			packageId:                   t.packageId,
		}
		c.load(loader)
		found = append(found, c)
		// This copy goes on with one of the new files itself. So a chain of
		// imports doesn't have to wake another copy for each step.
		t = nil
		for _, s := range c.subTasks {
			if !b.claim(s) {
				continue
			}
			if t == nil {
				t = s
			} else {
				b.add(s)
			}
		}
		if slop.Add(&b.busy, -1) == 1 {
			slop.Add(&b.last, allDone)
		}
		// Binding a JavaScript file can change how later errors explain it.
		if c.file != nil && !ast.IsSourceFileJS(c.file) && !c.file.IsBound() {
			binder.BindSourceFile(c.file)
			c.file.SymbolCount = ^c.file.SymbolCount
		}
		if t == nil {
			t = b.take()
		}
	}
	if loader.moduleResolutionError != nil || slop.Add(&b.clash, 0) > 0 {
		panic("the caller has to see this for itself")
	}
	b.found[me] = found
	b.packages[me] = loader.resolver.GetResolutionData().Packages().Clone()
	b.asked[me] = bytes.Clone(slop.Asked[asked:])
}

// loadedFiles has the files from the copies while the caller walks.
var loadedFiles map[tspath.RootedFilePath]*parseTask

func (w *filesParser) loadInCopies(loader *fileLoader, tasks []*parseTask) {
	options := loader.opts.Config.CompilerOptions()
	_, usual := loader.resolver.(*module.DefaultResolver)
	if len(tasks) == 0 || !usual || loader.tracing != nil || loader.opts.SkipModuleResolution ||
		loader.opts.SingleThreaded.DefaultIfUnknown(options.SingleThreaded).IsTrue() ||
		// A trace shows which lookups came earlier.
		options.TraceResolution.IsTrue() ||
		// These remember more between files than the copies hand over.
		len(loader.contentMapperExtensions) > 0 || loader.opts.canUseProjectReferenceSource() ||
		options.PreserveSymlinks.IsTrue() || !loader.caseSensitivity.IsCaseSensitive() {
		return
	}
	if h, ok := loader.host.(interface{ LoadsAlone() bool }); ok && h.LoadsAlone() {
		return
	}
	if h, ok := loader.host.(keeper); ok && h.KeepsSourceFiles() {
		// Most of what a small project needs is there already.
		own := 0
		for _, t := range tasks {
			if t.libFile == nil {
				own++
			}
		}
		if own < fewFiles {
			return
		}
	}
	if options.UsesWildcardTypes() {
		// Copies can't list folders, but the file system remembers these.
		module.GetAutomaticTypeDirectiveNames(options, loader.opts.Config.BaseDirectory(), loader.host.FS())
	}
	var b *board
	ok := slop.Share(loaders, func() {
		b = newBoard(len(tasks))
		ast.ShareIds()
		// The largest files are among those of the language itself.
		for _, libs := range []bool{true, false} {
			for _, t := range tasks {
				if (t.libFile != nil) == libs && b.claim(t) {
					b.add(t)
				}
			}
		}
		if b.last == 0 {
			b.last = allDone
		}
	}, func(me int) { b.work(loader, me) })
	ast.KeepIds(ok)
	if !ok {
		return
	}
	loadedFiles = make(map[tspath.RootedFilePath]*parseTask, b.files)
	for _, found := range b.found {
		for _, t := range found {
			loadedFiles[t.normalizedFilePath] = t
		}
	}
	for _, p := range b.packages {
		loader.resolver.GetResolutionData().Packages().Merge(p)
	}
	for _, list := range b.asked {
		slop.Asked = append(slop.Asked, list...)
	}
}

// keeper is a host that remembers files from one program to the next.
type keeper interface {
	KeepSourceFile(*ast.SourceFile)
	KeepsSourceFiles() bool
}

func (t *parseTask) loadOrTake(loader *fileLoader) {
	c := loadedFiles[t.normalizedFilePath]
	if c == nil || c.isForAutomaticTypeDirective != t.isForAutomaticTypeDirective ||
		c.file == nil && !t.isForAutomaticTypeDirective || (c.libFile == nil) != (t.libFile == nil) ||
		t.failedLookup || t.isContentMapperSupplemental || t.file != nil {
		t.load(loader)
		return
	}
	// These fields differ between tasks for the same file.
	c.includeReason, c.packageId, c.libFile = t.includeReason, t.packageId, t.libFile
	c.increaseDepth, c.elideOnDepth = t.increaseDepth, t.elideOnDepth
	*t = *c
	if t.file == nil {
		return
	}
	loader.totalFileCount.Add(1)
	if t.libFile != nil {
		loader.libFileCount.Add(1)
	}
	if h, ok := loader.host.(keeper); ok {
		h.KeepSourceFile(t.file)
	}
	for _, s := range t.subTasks {
		if s.libFile != nil {
			s.libFile = loader.pathForLibFile(s.libFile.Name)
		}
	}
}

// boundPrograms has the programs that asked for their files to be bound. Until
// then, --extendedDiagnostics must not count the symbols that the copies made.
// Those files have the complement of their count, which is negative.
var boundPrograms = map[*Program]bool{}

func (p *Program) BindSourceFiles() {
	boundPrograms[p] = true
	wg := core.NewWorkGroup(p.SingleThreaded())
	for _, file := range p.files {
		if !file.IsBound() {
			wg.Queue(func() {
				if p.hosts.Tracing != nil {
					defer p.hosts.Tracing.Push(tracing.PhaseBind, "bindSourceFile", map[string]any{"path": string(file.PathKey())}, true)()
				}
				binder.BindSourceFile(file)
			})
		}
	}
	wg.RunAndWait()
}

func (p *Program) fileSymbols() (n int) {
	for _, file := range p.files {
		if file.SymbolCount >= 0 {
			n += file.SymbolCount
		} else if boundPrograms[p] {
			n += ^file.SymbolCount
		}
	}
	return n
}

func (w *filesParser) parse(loader *fileLoader, tasks []*parseTask) {
	w.loadInCopies(loader, tasks)
	w.start(loader, tasks, 0)
	w.wg.RunAndWait()
	loadedFiles = nil
}

// start is Go's own, apart from loadOrTake.
func (w *filesParser) start(loader *fileLoader, tasks []*parseTask, depth int) {
	for i, task := range tasks {
		if task.path == "" {
			panic("parse task must have a path key: " + task.normalizedFilePath.AsString())
		}
		candidate := getParseTaskData(task)
		data, loaded := w.taskDataByPath.LoadOrStore(task.path, candidate)
		if loaded {
			putParseTaskData(candidate)
		}

		w.wg.Queue(func() {
			data.mu.Lock()
			defer data.mu.Unlock()

			startSubtasks := false
			if loaded {
				if existingTask, ok := data.tasks[task.normalizedFilePath]; ok {
					tasks[i].loadedTask = existingTask
				} else {
					data.tasks[task.normalizedFilePath] = task
					// This is new task for file name - so load subtasks if there was loading for any other casing
					startSubtasks = data.startedSubTasks
				}
			}

			// Propagate packageId to data if we have one and data doesn't yet
			if data.packageId.Name == "" && task.packageId.Name != "" {
				data.packageId = task.packageId
			}

			currentDepth := core.IfElse(task.increaseDepth, depth+1, depth)
			lowered := currentDepth < data.lowestDepth
			if lowered {
				// If we're seeing this task at a lower depth than before,
				// reprocess its subtasks to ensure they are loaded.
				data.lowestDepth = currentDepth
				startSubtasks = true
				data.startedSubTasks = true
			}

			if task.elideOnDepth && currentDepth > w.maxDepth {
				return
			}

			for _, taskByFileName := range data.tasks {
				loadSubTasks := startSubtasks
				if !taskByFileName.loaded {
					taskByFileName.loadOrTake(loader)
					if taskByFileName.redirectedParseTask != nil {
						// Always load redirected task
						loadSubTasks = true
						data.startedSubTasks = true
					}
				}
				if loadSubTasks && (lowered || !taskByFileName.startedSubTasks) {
					taskByFileName.startedSubTasks = true
					w.start(loader, taskByFileName.subTasks, data.lowestDepth)
				}
			}
		})
	}
}
