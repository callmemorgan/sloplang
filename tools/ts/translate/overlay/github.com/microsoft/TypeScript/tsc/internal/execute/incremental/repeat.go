package incremental

import (
	"context"
	"maps"
	"os"
	"slices"
	"strconv"
	"strings"
	"unsafe"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/collections"
	"github.com/microsoft/TypeScript/tsc/internal/compiler"
	"github.com/microsoft/TypeScript/tsc/internal/core"
	"github.com/microsoft/TypeScript/tsc/internal/module"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
	"slop"
)

// Repeat is a program that a later run can go on from. It knows the errors of
// every file and which files each one uses, like a program with .tsbuildinfo, and
// finds what a change affects in the same way. The difference is that the old
// program is still here. So the first edit to a file can compare the old and the
// new declarations, instead of treating every file that uses it as changed.
//
// Everything that needs a checker runs in a copy of the program, so the saved
// heap has the syntax trees and the results but no types.
type Repeat struct {
	program *compiler.Program
	snap    *snapshot
	old     *Repeat // what this one starts from, until it has its own results
	made    bool    // loaded again, and not only changed in place
	ran     bool
	failed  bool // the copies failed, so the program does the work itself
	whole   bool // every file has its errors, so this can be saved
	lost    compiler.Lost
	work    map[tspath.PathKey]int // see compiler.Noted
	claims  compiler.Claims
	globals []*ast.Diagnostic
	joins   map[tspath.PathKey]*collections.Set[tspath.PathKey] // see joined
	apart   map[*ast.SourceFile]bool                            // see contained
	noting  bool                                                // SLOP_STATE_WHY is 2
	notes   string                                              // for that

	accepted string  // a narrower parameter that these same callers passed
	previous *Repeat // one earlier result, for undoing a large check

	// What the last run did, for tests.
	Checked, Signatures int
}

var _ compiler.ProgramLike = (*Repeat)(nil)

// NewRepeat starts from old, or from nothing if that is nil. made says that old
// and program may have different files and imports.
func NewRepeat(program *compiler.Program, old *Repeat, made bool) *Repeat {
	return &Repeat{program: program, old: old, made: made}
}

func (r *Repeat) Program() *compiler.Program     { return r.program }
func (r *Repeat) Options() *core.CompilerOptions { return r.program.Options() }
func (r *Repeat) GetSourceFiles() []*ast.SourceFile {
	return r.program.GetSourceFiles()
}
func (r *Repeat) GetSourceFile(name tspath.RootedFilePath) *ast.SourceFile {
	return r.program.GetSourceFile(name)
}
func (r *Repeat) GetConfigFileParsingDiagnostics() []*ast.Diagnostic {
	return r.program.GetConfigFileParsingDiagnostics()
}
func (r *Repeat) GetSyntacticDiagnostics(ctx context.Context, file *ast.SourceFile) []*ast.Diagnostic {
	return r.program.GetSyntacticDiagnostics(ctx, file)
}
func (r *Repeat) GetBindDiagnostics(ctx context.Context, file *ast.SourceFile) []*ast.Diagnostic {
	return r.program.GetBindDiagnostics(ctx, file)
}
func (r *Repeat) GetProgramDiagnostics() []*ast.Diagnostic { return r.program.GetProgramDiagnostics() }
func (r *Repeat) GetDeclarationDiagnostics(ctx context.Context, file *ast.SourceFile) []*ast.Diagnostic {
	return r.program.GetDeclarationDiagnostics(ctx, file)
}
func (r *Repeat) GetSuggestionDiagnostics(ctx context.Context, file *ast.SourceFile) []*ast.Diagnostic {
	return r.program.GetSuggestionDiagnostics(ctx, file)
}
func (r *Repeat) Emit(ctx context.Context, options compiler.EmitOptions) *compiler.EmitResult {
	return r.program.Emit(ctx, options)
}
func (r *Repeat) CommonSourceDirectory() tspath.RootedDirectoryPath {
	return r.program.CommonSourceDirectory()
}
func (r *Repeat) IsSourceFileDefaultLibrary(path tspath.PathKey) bool {
	return r.program.IsSourceFileDefaultLibrary(path)
}

func (r *Repeat) GetGlobalDiagnostics(ctx context.Context) []*ast.Diagnostic {
	r.run(ctx)
	if r.failed {
		return r.program.GetGlobalDiagnostics(ctx)
	}
	return r.globals
}

func (r *Repeat) GetSemanticDiagnostics(ctx context.Context, file *ast.SourceFile) []*ast.Diagnostic {
	r.run(ctx)
	if r.failed {
		out := r.program.GetSemanticDiagnostics(ctx, file)
		return append(out, r.program.GetGlobalDiagnostics(ctx)...)
	}
	var out []*ast.Diagnostic
	for _, f := range r.program.GetSourceFiles() {
		if file == nil || f == file {
			list, ok := r.snap.semanticDiagnosticsPerFile.Load(f.PathKey())
			if !ok {
				panic("a file without a result")
			}
			out = append(out, compiler.FilterNoEmitSemanticDiagnostics(list.diagnostics, r.program.Options())...)
			out = append(out, r.program.GetIncludeProcessorDiagnostics(f)...)
		}
	}
	return out
}

// Whole says whether a later run can go on from here.
func (r *Repeat) Whole() bool { return r.whole }

// Ran says whether this run got as far as checking types.
func (r *Repeat) Ran() bool { return r.ran }

func (r *Repeat) run(ctx context.Context) {
	if r.ran {
		return
	}
	r.ran = true
	r.program.BindSourceFiles()
	if r.old == nil {
		r.first(ctx)
	} else {
		r.next(ctx)
	}
}

// describe has no hash of the text. Two versions of a file are the same when
// they are the same syntax tree.
func (r *Repeat) describe(file *ast.SourceFile) *FileInfo {
	version := "@" + strconv.FormatUint(uint64(uintptr(unsafe.Pointer(file))), 16)
	return &FileInfo{
		version:            version,
		affectsGlobalScope: fileAffectsGlobalScope(file) || len(file.GlobalExports) > 0,
		impliedNodeFormat:  r.program.GetSourceFileMetaData(file.PathKey()).ImpliedNodeFormat,
	}
}

func (r *Repeat) store(file *ast.SourceFile, list []*ast.Diagnostic) {
	for _, d := range list {
		if d.File() == nil {
			// An error about no file belongs to the whole program. If this file
			// changes, another one could still cause it.
			r.whole = false
		}
	}
	if list == nil {
		list = []*ast.Diagnostic{}
	}
	r.snap.semanticDiagnosticsPerFile.Store(file.PathKey(), &DiagnosticsOrBuildInfoDiagnosticsWithFileName{diagnostics: list})
}

func (r *Repeat) first(ctx context.Context) {
	files, numbers := r.program.GetSourceFiles(), r.program.FileNumbers()
	r.snap = &snapshot{options: r.program.Options()}
	joins := map[tspath.PathKey]*collections.Set[tspath.PathKey]{}
	signatures := make(map[*ast.SourceFile]string, len(files))
	found, ok := r.program.CheckInCopies(ctx, files, nil, func(w *ast.ReplyWriter, mine []*ast.SourceFile) {
		defer r.program.Alone()()
		for _, file := range mine {
			w.Int(numbers[file])
			r.writeReferences(w, numbers, r.references(file))
			r.writeReferences(w, numbers, r.joined()[file.PathKey()])
			w.Text(r.writeVisible(ctx, file, nil))
		}
		w.Int(0)
	}, func(reply *ast.ReplyReader) {
		for i := reply.Int(); i > 0; i = reply.Int() {
			r.readReferences(reply, files[i-1], joins)
			signatures[files[i-1]] = reply.Text()
		}
	})
	if !ok {
		r.failed = true
		return
	}
	// Without Settled, checking only some of the files could give other errors.
	r.globals, r.whole, r.Checked = found.Globals, len(found.Globals) == 0 && found.Settled, len(files)
	r.lost, r.work, r.claims, r.joins = found.Lost, found.Work, compiler.Claims{}, joins
	r.claims.Add(found.Claims)
	for _, file := range files {
		info := r.describe(file)
		info.signature = signatures[file]
		r.snap.fileInfos.Store(file.PathKey(), info)
		r.store(file, found.Errors[file])
	}
}

func (r *Repeat) writeReferences(w *ast.ReplyWriter, numbers map[*ast.SourceFile]int, refs *collections.Set[tspath.PathKey]) {
	if refs == nil {
		w.Int(0)
		return
	}
	w.Int(refs.Len())
	for path := range refs.Keys() {
		if file := r.program.GetSourceFileByPath(path); file != nil {
			w.Int(numbers[file])
		} else {
			w.Int(0)
			w.Text(string(path))
		}
	}
}

// readReferences reads the files that a file uses, and those that share a
// declaration with it.
func (r *Repeat) readReferences(reply *ast.ReplyReader, file *ast.SourceFile, joins map[tspath.PathKey]*collections.Set[tspath.PathKey]) {
	read := func() *collections.Set[tspath.PathKey] {
		n := reply.Int()
		if n == 0 {
			return nil
		}
		refs := collections.NewSetWithSizeHint[tspath.PathKey](n)
		for ; n > 0; n-- {
			if i := reply.Int(); i > 0 {
				refs.Add(r.program.GetSourceFiles()[i-1].PathKey())
			} else {
				refs.Add(tspath.PathKey(reply.Text()))
			}
		}
		return refs
	}
	if refs := read(); refs != nil {
		r.snap.referencedMap.storeReferences(file.PathKey(), refs)
	} else {
		r.snap.referencedMap.references.Delete(file.PathKey())
	}
	if joined := read(); joined != nil {
		joins[file.PathKey()] = joined
	} else {
		delete(joins, file.PathKey())
	}
}

// Undo reuses the last result only if all the source files match. The
// caller has already checked the other inputs and ruled out a reload.
// Keep the result we just left, so a redo costs the same as an undo.
func (r *Repeat) Undo(p *compiler.Program) *Repeat {
	before := r.previous
	if before == nil {
		return nil
	}
	a, b := before.GetSourceFiles(), p.GetSourceFiles()
	if len(a) != len(b) {
		return nil
	}
	for i, file := range a {
		if file != b[i] && (file.PathKey() != b[i].PathKey() || file.Text() != b[i].Text()) {
			return nil
		}
	}
	r.previous, before.previous = nil, r
	before.Checked, before.Signatures = 0, 0
	return before
}

// forUpdate keeps the old results intact. Only the indexes that next
// changes need their own storage. Their entries, including the error
// lists and descriptions, are replaced as a unit.
func (r *Repeat) forUpdate() *Repeat {
	next := *r
	next.snap = &snapshot{options: r.snap.options}
	r.snap.fileInfos.Range(func(path tspath.PathKey, info *FileInfo) bool {
		next.snap.fileInfos.Store(path, info)
		return true
	})
	r.snap.referencedMap.references.Range(func(path tspath.PathKey, refs *collections.Set[tspath.PathKey]) bool {
		next.snap.referencedMap.storeReferences(path, refs)
		return true
	})
	r.snap.semanticDiagnosticsPerFile.Range(func(path tspath.PathKey, list *DiagnosticsOrBuildInfoDiagnosticsWithFileName) bool {
		next.snap.semanticDiagnosticsPerFile.Store(path, list)
		return true
	})
	next.joins, next.work, next.claims = maps.Clone(r.joins), maps.Clone(r.work), maps.Clone(r.claims)
	next.lost = compiler.Lost{
		Keys: maps.Clone(r.lost.Keys), Early: maps.Clone(r.lost.Early), Writes: maps.Clone(r.lost.Writes),
		Unknown: maps.Clone(r.lost.Unknown), Tried: maps.Clone(r.lost.Tried),
	}
	return &next
}

func (r *Repeat) next(ctx context.Context) {
	files := r.program.GetSourceFiles()
	replies, ok := slop.Copies(1, func(int) string { return r.plan(ctx) })
	if !ok {
		slop.Restart()
	}
	old := r.old
	r.old = nil
	if replies[0] == "" {
		// Reuse the loaded program, but divide all files as on the first
		// check. Every worker now uses just one checker for its share.
		if os.Getenv("SLOP_STATE_WHY") == "2" {
			os.Stderr.WriteString("state: many users of a removed export\n")
		}
		old.previous, r.previous = nil, old
		r.first(ctx)
		return
	}
	reply := &ast.ReplyReader{Reply: replies[0], Files: files}
	if r.globals = reply.Diagnostics(); len(r.globals) > 0 {
		return
	}
	if reply.Int() != 0 {
		old.previous, r.previous = nil, old
		old = old.forUpdate()
	}
	r.whole, r.joins = true, old.joins
	if r.made {
		r.snap = &snapshot{options: r.program.Options()}
		for _, file := range files {
			path := file.PathKey()
			info := r.describe(file)
			if was, ok := old.snap.fileInfos.Load(path); ok && was.version == info.version {
				info.signature = was.signature
			}
			r.snap.fileInfos.Store(path, info)
			if refs, _ := old.snap.referencedMap.getReferences(path); refs != nil {
				r.snap.referencedMap.storeReferences(path, refs)
			}
			if list, ok := old.snap.semanticDiagnosticsPerFile.Load(path); ok {
				r.snap.semanticDiagnosticsPerFile.Store(path, list)
			}
		}
	} else {
		// The old results aren't needed any more, so change them in place.
		r.snap = old.snap
		for _, file := range files {
			if old.program.GetSourceFileByPath(file.PathKey()) != file {
				r.snap.fileInfos.Store(file.PathKey(), r.describe(file))
			}
		}
	}
	for i := reply.Int(); i > 0; i = reply.Int() {
		r.readReferences(reply, files[i-1], r.joins)
	}
	signatures := map[*ast.SourceFile]string{}
	for i := reply.Int(); i > 0; i = reply.Int() {
		signatures[files[i-1]] = reply.Text()
	}
	again := map[*ast.SourceFile]bool{}
	for i := reply.Int(); i > 0; i = reply.Int() {
		r.store(files[i-1], reply.Diagnostics())
		again[files[i-1]] = true
	}
	r.Signatures = len(again)
	var left []*ast.SourceFile
	for i := reply.Int(); i > 0; i = reply.Int() {
		left = append(left, files[i-1])
		again[files[i-1]] = true
	}
	changed, doubt := map[*ast.SourceFile]bool{}, map[*ast.SourceFile]bool{}
	for i := reply.Int(); i > 0; i = reply.Int() {
		changed[files[i-1]], doubt[files[i-1]] = true, true
	}
	noted := compiler.NewNoted()
	noted.Read(r.program, reply)
	r.accepted = reply.Text()
	slop.Asked = append(slop.Asked, reply.Text()...)
	if notes := reply.Text(); notes != "" {
		os.Stderr.WriteString(notes)
	}
	if !noted.Settled {
		slop.Restart()
	}
	if len(left) > 0 {
		known := maps.Clone(old.lost.Keys)
		maps.Copy(known, noted.Keys)
		found, ok := r.program.CheckInCopies(ctx, left, known, func(w *ast.ReplyWriter, mine []*ast.SourceFile) {
			defer r.program.Alone()()
			numbers := r.program.FileNumbers()
			for _, file := range mine {
				w.Int(numbers[file])
				w.Text(r.writeVisible(ctx, file, nil))
			}
			w.Int(0)
		}, func(reply *ast.ReplyReader) {
			for i := reply.Int(); i > 0; i = reply.Int() {
				signatures[files[i-1]] = reply.Text()
			}
		})
		if !ok || !found.Settled {
			slop.Restart()
		}
		for _, file := range left {
			r.store(file, found.Errors[file])
		}
		noted.Lost.Add(found.Lost)
		maps.Copy(noted.Work, found.Work)
		noted.Claims = append(noted.Claims, found.Claims...)
	}
	if !noted.Agree(old.lost.Keys, old.claims) || old.claims.ReadBefore(noted.Claims) {
		slop.Restart()
	}
	r.lost, r.work, r.claims = old.lost, old.work, old.claims
	r.claims.Trim(r.program)
	for file := range again {
		if path := file.PathKey(); !slices.Equal(r.lost.Keys[path], noted.Keys[path]) {
			changed[file], doubt[file] = true, true
		}
	}
	for _, file := range left {
		// All files that use these were checked too, so nothing is in doubt.
		changed[file] = true
		delete(doubt, file)
	}
	r.lost.Next(old.program, r.program, again, changed)
	r.lost.Add(noted.Lost)
	maps.Copy(r.work, noted.Work)
	r.Checked = len(again)
	if r.made {
		gone := func(path tspath.PathKey) bool { return r.program.GetSourceFileByPath(path) == nil }
		maps.DeleteFunc(r.work, func(path tspath.PathKey, _ int) bool { return gone(path) })
		maps.DeleteFunc(r.joins, func(path tspath.PathKey, _ *collections.Set[tspath.PathKey]) bool { return gone(path) })
	}
	if why := r.program.CouldLose(r.lost, changed, doubt); why != "" {
		if os.Getenv("SLOP_STATE_WHY") == "2" {
			os.Stderr.WriteString("state: " + why + "\n")
		}
		slop.Restart()
	}
	// The declarations of an affected file can differ from the last ones too.
	for file := range again {
		info, _ := r.snap.fileInfos.Load(file.PathKey())
		next := *info
		next.signature = signatures[file]
		r.snap.fileInfos.Store(file.PathKey(), &next)
	}
	for _, file := range files {
		list, _ := r.snap.semanticDiagnosticsPerFile.Load(file.PathKey())
		if !again[file] && len(list.diagnostics) > 0 {
			r.snap.semanticDiagnosticsPerFile.Store(file.PathKey(), repopulateDiagnosticsOfFile(list, r.program, file))
		}
	}
}

// plan runs in a copy. An empty reply asks for another complete check.
// Otherwise the reply has the errors of a new checker, the changed
// references and signatures, the errors of the files that this copy checked, the
// files that others should check, those that changed or use something that did, what
// the watch noticed, the questions to the disk and notes for SLOP_STATE_WHY=2.
func (r *Repeat) plan(ctx context.Context) string {
	r.noting = os.Getenv("SLOP_STATE_WHY") == "2"
	p, old := r.program, r.old
	copies := p.Copies()
	defer p.Alone()()
	defer old.program.Alone()()
	asked := len(slop.Asked)
	files, numbers := p.GetSourceFiles(), p.FileNumbers()
	w := &ast.ReplyWriter{Files: numbers}
	globals := p.NewGlobalDiagnostics()
	w.Diagnostics(globals)
	if len(globals) > 0 {
		return string(w.Bytes) // An ordinary run stops here too.
	}
	watch := p.Watch(numbers)
	watch.AnyWay = true

	refsOut := &ast.ReplyWriter{Files: numbers}
	// First find the files that differ, and in what.
	s := &snapshot{options: p.Options()}
	everything := false
	var edited []*ast.SourceFile // with a new text, so the declarations may be the same
	var others []*ast.SourceFile // new ones, and those where names mean something else
	var gone []tspath.PathKey
	global := map[tspath.PathKey]bool{}
	again := map[tspath.PathKey]bool{} // to check again
	var adding []tspath.PathKey        // with `declare module` before
	for _, file := range old.program.GetSourceFiles() {
		if len(file.ModuleAugmentations) > 0 {
			adding = append(adding, file.PathKey())
		}
	}
	for _, file := range files {
		path := file.PathKey()
		same := old.program.GetSourceFileByPath(path) == file
		refs, _ := old.snap.referencedMap.getReferences(path)
		// An edit elsewhere can change what `declare module` adds to this file.
		if !same || r.made || r.joined()[path] != nil || refs != nil && slices.ContainsFunc(adding, refs.Has) {
			info := r.describe(file)
			was, known := old.snap.fileInfos.Load(path)
			next := r.references(file)
			apart := !r.joined()[path].Equals(old.joins[path])
			differs := apart || !next.Equals(refs)
			if differs && known && same {
				for path := range next.Keys() {
					if refs == nil || !refs.Has(path) {
						r.why("a new reference to", path)
					}
				}
				if refs != nil {
					for path := range refs.Keys() {
						if !next.Has(path) {
							r.why("no reference to", path)
						}
					}
				}
			}
			if differs {
				refsOut.Int(numbers[file])
				r.writeReferences(refsOut, numbers, next)
				r.writeReferences(refsOut, numbers, r.joined()[path])
				refs = next
			}
			if known && !same {
				edited = append(edited, file)
			}
			if !known {
				everything = everything || info.affectsGlobalScope
				others = append(others, file)
			} else if info.affectsGlobalScope != was.affectsGlobalScope || !same && !slices.Equal(file.AmbientModuleNames, old.program.GetSourceFileByPath(path).AmbientModuleNames) {
				everything = true
			} else if info.impliedNodeFormat != was.impliedNodeFormat || apart || same && differs ||
				r.made && (p.LeadsElsewhere(old.program, path) || p.IsSourceFileFromExternalLibrary(file) != old.program.IsSourceFileFromExternalLibrary(file)) {
				others = append(others, file)
				r.why("other references", path)
			}
		}
		if refs != nil {
			s.referencedMap.storeReferences(path, refs)
		}
		if was, known := old.snap.fileInfos.Load(path); known && was.affectsGlobalScope {
			global[path] = true
		}
	}
	refsOut.Int(0)
	if r.made {
		// The first of several files decides what the type of a global variable
		// is, and the members of a union have the order of their files.
		for _, file := range shifted(old.program, p) {
			others = append(others, file)
			r.why("another place", file.PathKey())
		}
		old.snap.fileInfos.Range(func(path tspath.PathKey, was *FileInfo) bool {
			if p.GetSourceFileByPath(path) == nil {
				everything = everything || was.affectsGlobalScope
				gone = append(gone, path)
			}
			return true
		})
	}

	// Then find what that affects, by following each changed name from file to
	// file.
	x := &spread{r: r, ctx: ctx, s: s, watch: watch, numbers: numbers, copies: copies, everything: everything, global: global, again: again, changes: map[tspath.PathKey]map[string]bool{},
		needs: map[tspath.PathKey]map[string]map[string]bool{}, looks: map[*ast.SourceFile]*look{}}
	if !r.made && !everything && len(edited) == 1 && x.manyMissing(edited[0]) {
		return ""
	}
	for _, file := range p.WrongFromTheStart() {
		again[file.PathKey()] = true
		r.why("an error from the start", file.PathKey())
	}
	if !everything {
		x.follow(edited, others, gone)
	}
	var moved []int
	for file := range x.looks {
		moved = append(moved, numbers[file])
	}
	if !x.everything {
		r.addWrong(s, edited, again, global)
		var todo []*ast.SourceFile
		for path := range again {
			todo = append(todo, p.GetSourceFileByPath(path))
		}
		if x.left != nil || !x.look(todo) {
			x.leave(todo)
		}
	}
	// Copying the indexes costs more than repeating a small check.
	// Keep one previous version only after a change with many users.
	if !r.made && len(edited) == 1 && (x.everything || len(x.looks)+len(x.left) >= 16) {
		w.Int(1)
	} else {
		w.Int(0)
	}
	w.Bytes = append(w.Bytes, refsOut.Bytes...)
	for file, one := range x.looks {
		w.Int(numbers[file])
		w.Text(one.signature)
	}
	w.Int(0)
	for file, one := range x.looks {
		w.Int(numbers[file])
		w.Diagnostics(one.errors)
	}
	w.Int(0)
	if x.everything {
		r.why("everything", "")
		x.leave(files)
	}
	for _, file := range files {
		if x.left[file] {
			w.Int(numbers[file])
		}
	}
	w.Int(0)
	for _, i := range moved {
		w.Int(i)
	}
	w.Int(0)
	watch.Write(ctx, w)
	w.Text(r.accepted)
	w.Text(string(slop.Asked[asked:]))
	w.Text(r.notes)
	return string(w.Bytes)
}

func (r *Repeat) why(text string, path tspath.PathKey) {
	if r.noting {
		r.notes += "state: " + text + " " + string(path) + "\n"
	}
}

// references are the files that an ordinary incremental program keeps, and those
// that it misses: files that add to a declaration in this one, and modules that
// TypeScript imports by itself.
func (r *Repeat) references(file *ast.SourceFile) *collections.Set[tspath.PathKey] {
	refs := getReferencedFiles(r.program, file)
	if refs == nil {
		refs = &collections.Set[tspath.PathKey]{}
	}
	c, done := r.program.GetTypeCheckerForFile(context.TODO(), file)
	declared := file.AsNode().Locals()
	if file.Symbol != nil {
		addReferencedFilesFromSymbol(file, refs, c.GetMergedSymbol(file.Symbol))
		declared = file.Symbol.Exports()
	}
	for _, symbol := range declared {
		if merged := c.GetMergedSymbol(symbol); merged != symbol {
			addReferencedFilesFromSymbol(file, refs, merged)
		}
	}
	done()
	if joined := r.joined()[file.PathKey()]; joined != nil {
		for path := range joined.Keys() {
			refs.Add(path)
		}
	}
	found := refs
	refs = &collections.Set[tspath.PathKey]{}
	for path := range found.Keys() {
		if to := r.program.GetSourceFileByPath(path); to == nil || !r.contained(to) {
			refs.Add(r.key(path))
		}
	}
	// Go has no reference for most calls of require, or for `declare module` if
	// that is an error. A file that isn't part of the program could be later.
	_, jsx := r.program.GetJSXRuntimeImportSpecifier(file.PathKey())
	for _, specifier := range slices.Concat(file.Imports(), file.ModuleAugmentations, []*ast.Node{jsx, r.program.GetImportHelpersImportSpecifier(file.PathKey())}) {
		if specifier != nil && ast.IsStringLiteralLike(specifier) {
			if to := r.program.GetResolvedModuleFromModuleSpecifier(file, specifier); to != nil && to.IsResolved() && r.program.GetSourceFile(to.ResolvedFileName) != nil {
				r.stands(to, func(path tspath.PathKey) { refs.Add(path) })
			}
		}
	}
	if refs.Len() == 0 {
		return nil
	}
	return refs
}

// key gives the path of the file that the program uses for a path. It uses only
// one of two copies of the same package.
func (r *Repeat) key(path tspath.PathKey) tspath.PathKey {
	if file := r.program.GetSourceFileByPath(path); file != nil {
		return file.PathKey()
	}
	return path
}

// stands gives the path of the file for a module.
func (r *Repeat) stands(to *module.ResolvedModule, give func(tspath.PathKey)) {
	paths := &collections.Set[tspath.PathKey]{}
	addReferencedFileFromFileName(r.program, to.ResolvedFileName, paths)
	for path := range paths.Keys() {
		give(r.key(path))
	}
}

// contained says whether a file has `declare module` only for ambient modules
// and declaration files, and whatever those blocks name is global or declared
// only here. So a change in another file can't change those modules through this
// one, and nothing refers to it for them. But if this file changes there, or
// comes or goes, any file could see it.
func (r *Repeat) contained(file *ast.SourceFile) bool {
	if len(file.ModuleAugmentations) == 0 {
		return false
	}
	is, known := r.apart[file]
	if !known {
		is = r.needsNothing(file)
		if r.apart == nil {
			r.apart = map[*ast.SourceFile]bool{}
		}
		r.apart[file] = is
	}
	return is
}

func (r *Repeat) needsNothing(file *ast.SourceFile) bool {
	if file.Symbol == nil {
		return false
	}
	c, done := r.program.GetTypeCheckerForFile(context.TODO(), file)
	defer done()
	// elsewhere says whether another file declares a name in one of the scopes. If
	// that file is global, a change in it counts for all files anyway.
	elsewhere := func(name *ast.Node) bool {
		for at := name.Parent; at != nil; at = at.Parent {
			if !ast.IsModuleDeclaration(at) && !ast.IsSourceFile(at) || at.Symbol() == nil {
				continue
			}
			symbol := c.GetMergedSymbol(at.Symbol()).Exports()[name.Text()]
			if symbol == nil {
				continue
			} else if ast.IsSourceFile(at) {
				return true
			}
			for _, declaration := range c.GetMergedSymbol(symbol).Declarations() {
				if from := ast.GetSourceFileOfNode(declaration); from != file && (from == nil || !fileAffectsGlobalScope(from)) {
					return true
				}
			}
		}
		return file.AsNode().Locals()[name.Text()] != nil
	}
	var needs func(*ast.Node) bool
	needs = func(node *ast.Node) bool {
		switch {
		case ast.IsIdentifier(node):
			return !ofMember(node) && !ast.IsDeclarationName(node) && elsewhere(node)
		case ast.IsImportTypeNode(node) || ast.IsImportDeclaration(node) || ast.IsExportDeclaration(node) || ast.IsImportEqualsDeclaration(node):
			return true
		}
		return node.ForEachChild(needs)
	}
	for _, name := range file.ModuleAugmentations {
		if !ast.IsStringLiteral(name) || name.Parent.Body() != nil && needs(name.Parent.Body()) {
			return false
		}
		if to := r.program.GetResolvedModuleFromModuleSpecifier(file, name); to != nil && to.IsResolved() {
			if target := r.program.GetSourceFile(to.ResolvedFileName); target != nil && !target.IsDeclarationFile {
				return false
			}
		}
	}
	return true
}

// joined lists the files that have declarations of the same thing because of a
// `declare module` for another file. The checker can add those to a declaration
// that a third file exports, or that has another name.
func (r *Repeat) joined() map[tspath.PathKey]*collections.Set[tspath.PathKey] {
	if r.joins != nil {
		return r.joins
	}
	r.joins = map[tspath.PathKey]*collections.Set[tspath.PathKey]{}
	add := func(from, to tspath.PathKey) {
		if r.joins[from] == nil {
			r.joins[from] = &collections.Set[tspath.PathKey]{}
		}
		r.joins[from].Add(to)
	}
	for _, file := range r.program.GetSourceFiles() {
		if len(file.ModuleAugmentations) == 0 {
			continue
		}
		c, done := r.program.GetTypeCheckerForFile(context.TODO(), file)
		var walk func(symbol *ast.Symbol)
		walk = func(symbol *ast.Symbol) {
			for _, declaration := range c.GetMergedSymbol(symbol).Declarations() {
				if other := ast.GetSourceFileOfNode(declaration); other != nil && other != file {
					add(file.PathKey(), other.PathKey())
					add(other.PathKey(), file.PathKey())
				}
			}
			for _, one := range symbol.Exports() {
				walk(one)
			}
		}
		for _, name := range file.ModuleAugmentations {
			if symbol := name.Parent.Symbol(); symbol != nil && ast.IsStringLiteral(name) {
				walk(symbol)
			}
		}
		done()
	}
	return r.joins
}

// shifted lists files that p has in another order than old. The other files that
// are in both have the same order.
func shifted(old, p *compiler.Program) (files []*ast.SourceFile) {
	index := map[tspath.PathKey]int{}
	for i, file := range old.GetSourceFiles() {
		index[file.PathKey()] = i
	}
	// Find the longest list of files that kept their order. ends has the last
	// file of the best list with each length, and before has the one in front.
	var both, ends []int
	all := p.GetSourceFiles()
	before := make([]int, len(all))
	for i, file := range all {
		at, ok := index[file.PathKey()]
		if !ok {
			both = append(both, -1)
			continue
		}
		both = append(both, at)
		length, _ := slices.BinarySearchFunc(ends, at, func(end, at int) int { return both[end] - at })
		before[i] = -1
		if length > 0 {
			before[i] = ends[length-1]
		}
		if length == len(ends) {
			ends = append(ends, i)
		} else {
			ends[length] = i
		}
	}
	kept := map[int]bool{}
	if len(ends) > 0 {
		for i := ends[len(ends)-1]; i >= 0; i = before[i] {
			kept[i] = true
		}
	}
	for i, file := range all {
		if both[i] >= 0 && !kept[i] {
			files = append(files, file)
		}
	}
	return files
}

// reach adds a file and all that use it, even through others. It says whether
// one of them is global.
func (s *snapshot) reach(path tspath.PathKey, reached, global map[tspath.PathKey]bool) bool {
	queue, all := []tspath.PathKey{path}, false
	for len(queue) > 0 {
		path := queue[len(queue)-1]
		queue = queue[:len(queue)-1]
		if !reached[path] {
			reached[path] = true
			all = all || global[path]
			for user := range s.referencedMap.getReferencedBy(path) {
				if !reached[user] {
					queue = append(queue, user)
				}
			}
		}
	}
	return all
}

// A spread follows changes from file to file. An edit changes some of the names
// that a file exports. Only files that take one of those can have other errors,
// and those are checked. Then the names that such a file exports itself can
// change too. That is so if a type that wasn't written is another one now, or if
// the name needs one that has changed.
//
// A change can only get to a file through a name that it takes. A type that has
// changed inside, although its name is the same, counts for each name that leads
// to it.
type spread struct {
	r       *Repeat
	ctx     context.Context
	s       *snapshot
	watch   *compiler.Watch
	numbers map[*ast.SourceFile]int
	copies  int // how many of this one can work at the same time
	global  map[tspath.PathKey]bool
	again   map[tspath.PathKey]bool // to check again

	looks      map[*ast.SourceFile]*look
	changes    map[tspath.PathKey]map[string]bool            // the names in each file, or whole
	needs      map[tspath.PathKey]map[string]map[string]bool // see writeVisible
	queue      []tspath.PathKey
	everything bool                     // no telling what isn't affected
	left       map[*ast.SourceFile]bool // for the copies that check large projects
}

// A use is a file that takes a changed name from another one.
type use struct {
	user, path tspath.PathKey
	star       bool // the user exports all names again
}

// A look is all that this run finds out about a file.
type look struct {
	errors    []*ast.Diagnostic
	signature string
	needs     map[string]map[string]bool
}

// Work is counted as in compiler.Noted. Copies are worth their start if they take
// so much of it from this one, which is about three seconds. Each of them still
// has to work out many types by itself. commonWork is what it takes to meet most
// of the types that the files of a large project share.
const (
	worthCopies = 1_500_000
	commonWork  = 3_000_000
)

// A removed export can cause an error at every import. Following those
// errors and trying each position with a fresh checker can cost much more
// than checking the already loaded project in parallel. Prefer that when
// enough files import a missing name, or their users account for a large
// part of the previous check. An unused export needs no such work.
func (x *spread) manyMissing(file *ast.SourceFile) bool {
	path := file.PathKey()
	old := x.r.old.program.GetSourceFileByPath(path)
	if x.copies < 4 || file.Symbol == nil || old == nil || old.Symbol == nil {
		return false
	}
	missing := map[string]bool{}
	for name := range old.Symbol.Exports() {
		if file.Symbol.Exports()[name] == nil {
			missing[name] = true
		}
	}
	if len(missing) == 0 {
		return false
	}
	x.changes[path] = missing
	users := x.uses(path)
	delete(x.changes, path)
	if len(users) == 0 {
		return false
	}
	project := 0
	for _, cost := range x.r.old.work {
		project += cost
	}
	if project < commonWork {
		return false
	}
	if len(users) >= x.copies/2 {
		return true
	}
	reached := map[tspath.PathKey]bool{}
	for _, use := range users {
		if x.s.reach(use.user, reached, x.global) {
			return true
		}
	}
	work := 0
	for from := range reached {
		work += x.r.old.work[from]
	}
	return work/2 > project/5
}

// look checks files and describes what others can see of them. If that takes a
// large part of the work for the whole project, it does nothing and returns
// false. Copies that share out the files from the start are faster then.
func (x *spread) look(files []*ast.SourceFile) bool {
	files = slices.DeleteFunc(files, func(file *ast.SourceFile) bool { return file == nil || x.looks[file] != nil })
	slices.SortFunc(files, func(a, b *ast.SourceFile) int { return x.numbers[a] - x.numbers[b] })
	files = slices.Compact(files)
	// What a file took the last time tells what it could take now. This copy's
	// own copies start with the types that this one has met. So it first checks
	// the largest files itself, because otherwise each copy would work out the
	// same types.
	work := func(file *ast.SourceFile) int { return x.r.old.work[file.PathKey()] }
	total := 0
	for _, file := range files {
		total += work(file)
	}
	if n := x.watch.Work(); n < commonWork && total >= worthCopies {
		project := 0
		for _, n := range x.r.old.work {
			project += n
		}
		if total/2 > project/5 {
			x.r.why("this could take "+strconv.Itoa(total)+" of "+strconv.Itoa(project), "")
			return false
		}
	}
	var checked []*ast.SourceFile
	check := func(file *ast.SourceFile) {
		x.looks[file] = &look{errors: x.watch.Check(x.ctx, file)}
		checked = append(checked, file)
	}
	for len(files) > 0 {
		largest := slices.MaxFunc(files, func(a, b *ast.SourceFile) int { return work(a) - work(b) })
		n := min(x.copies, len(files))
		if n < 2 || total-max(work(largest), total/n) < worthCopies {
			break
		} else if x.watch.Work() >= commonWork {
			x.r.why("copies could save "+strconv.Itoa(total-max(work(largest), total/n)), "")
			x.split(files, n)
			files = nil
			break
		}
		check(largest)
		total -= work(largest)
		files = slices.DeleteFunc(files, func(file *ast.SourceFile) bool { return file == largest })
	}
	for _, file := range files {
		check(file)
	}
	if len(checked) == 0 {
		return true
	}
	// A description works out types that checking the files doesn't need. They
	// could change the errors that this checker finds next. For example, a type is
	// too deep only if none of its parts are known. So a copy does this.
	replies, ok := slop.Copies(1, func(int) string {
		w := &ast.ReplyWriter{Files: x.numbers}
		x.describe(w, checked)
		return string(w.Bytes)
	})
	x.read(replies, ok, nil)
	return true
}

// leave keeps files for the copies that the caller starts later.
func (x *spread) leave(files []*ast.SourceFile) {
	if x.left == nil {
		x.left = map[*ast.SourceFile]bool{}
	}
	for _, file := range files {
		if file != nil && x.looks[file] == nil {
			x.left[file] = true
		}
	}
}

// describe writes what others can see of some files. This checker mustn't check
// any more files.
func (x *spread) describe(w *ast.ReplyWriter, files []*ast.SourceFile) {
	r, asked, noted := x.r, len(slop.Asked), len(x.r.notes)
	for _, file := range files {
		all := map[string]map[string]bool{}
		text := r.writeVisible(x.ctx, file, all)
		w.Int(x.numbers[file])
		w.Text(text)
		for name, needs := range all {
			w.Int(len(needs) + 1)
			w.Text(name)
			for need := range needs {
				path, name, _ := strings.Cut(need, "\x00")
				number := x.numbers[r.program.GetSourceFileByPath(tspath.PathKey(path))]
				if w.Int(number); number == 0 {
					w.Text(path)
				}
				w.Text(name)
			}
		}
		w.Int(0)
	}
	w.Int(0)
	w.Text(string(slop.Asked[asked:]))
	w.Text(r.notes[noted:])
}

// read takes the replies of copies. They end with what describe wrote, and first
// reads the rest.
func (x *spread) read(replies []string, ok bool, first func(*ast.ReplyReader)) {
	if !ok {
		slop.Restart()
	}
	r, all := x.r, x.r.program.GetSourceFiles()
	for _, text := range replies {
		reply := &ast.ReplyReader{Reply: text, Files: all}
		if first != nil {
			first(reply)
		}
		for i := reply.Int(); i > 0; i = reply.Int() {
			one := x.looks[all[i-1]]
			one.signature, one.needs = reply.Text(), map[string]map[string]bool{}
			for left := reply.Int(); left > 0; left = reply.Int() {
				list := map[string]bool{}
				one.needs[reply.Text()] = list
				for ; left > 1; left-- {
					var path tspath.PathKey
					if number := reply.Int(); number > 0 {
						path = all[number-1].PathKey()
					} else {
						path = tspath.PathKey(reply.Text())
					}
					list[needs(path, reply.Text())] = true
				}
			}
		}
		slop.Asked = append(slop.Asked, reply.Text()...)
		r.notes += reply.Text()
	}
}

// split looks at files in n copies of this copy.
func (x *spread) split(files []*ast.SourceFile, n int) {
	r, all := x.r, x.r.program.GetSourceFiles()
	shares, loads := make([][]*ast.SourceFile, n), make([]int, n)
	largest := slices.Clone(files) // first
	slices.SortStableFunc(largest, func(a, b *ast.SourceFile) int { return r.old.work[b.PathKey()] - r.old.work[a.PathKey()] })
	for _, file := range largest {
		least := slices.Index(loads, slices.Min(loads))
		shares[least] = append(shares[least], file)
		loads[least] += r.old.work[file.PathKey()] + 1000
	}
	replies, ok := slop.Copies(n, func(k int) string {
		w := &ast.ReplyWriter{Files: x.numbers}
		x.watch.Split()
		mine := shares[k]
		slices.SortFunc(mine, func(a, b *ast.SourceFile) int { return x.numbers[a] - x.numbers[b] })
		asked := len(slop.Asked)
		for _, file := range mine {
			w.Int(x.numbers[file])
			w.Diagnostics(x.watch.Check(x.ctx, file))
		}
		w.Int(0)
		x.watch.Write(x.ctx, w)
		w.Text(string(slop.Asked[asked:]))
		x.describe(w, mine)
		return string(w.Bytes)
	})
	x.read(replies, ok, func(reply *ast.ReplyReader) {
		for i := reply.Int(); i > 0; i = reply.Int() {
			x.looks[all[i-1]] = &look{errors: reply.Diagnostics()}
		}
		x.watch.Others.Read(r.program, reply)
		slop.Asked = append(slop.Asked, reply.Text()...)
	})
	r.why("checked "+strconv.Itoa(len(files))+" files in "+strconv.Itoa(n)+" copies", "")
}

// visit compares what others can see of a file with the last run.
func (x *spread) visit(path tspath.PathKey) {
	if x.needs[path] != nil {
		return
	}
	file := x.r.program.GetSourceFileByPath(path)
	x.look([]*ast.SourceFile{file})
	one, names, ok := x.looks[file], []string(nil), false
	x.needs[path], x.again[path] = one.needs, true
	if was, known := x.r.old.snap.fileInfos.Load(path); known {
		names, ok = changedNames(was.signature, one.signature)
	}
	if !ok {
		names = []string{whole}
	}
	for _, name := range names {
		x.change(path, name)
	}
	x.r.why("changed "+strings.Join(names, ", ")+" in", path)
}

func (x *spread) change(path tspath.PathKey, name string) {
	switch name {
	case ast.InternalSymbolNameExportStar, ast.InternalSymbolNameModuleExports, ast.InternalSymbolNameExportEquals:
		name = whole // There is no telling which names have changed.
	}
	names := x.changes[path]
	if names[name] || names[whole] {
		return
	} else if names == nil {
		names = map[string]bool{}
		x.changes[path] = names
	}
	names[name] = true
	x.queue = append(x.queue, path)
	if name == declared || name == whole {
		x.elsewhere(path)
	}
}

// elsewhere follows what a file adds to other modules or to the global scope.
func (x *spread) elsewhere(path tspath.PathKey) {
	r := x.r
	if x.global[path] {
		x.everything = true
	}
	for _, r := range []*Repeat{r, r.old} {
		if file := r.program.GetSourceFileByPath(path); file != nil && len(file.ModuleAugmentations) > 0 {
			x.watch.Pause(func() { x.everything = r.contained(file) || x.everything })
			for _, name := range file.ModuleAugmentations {
				if ast.IsStringLiteral(name) {
					r.modules(file, name, x.added)
				}
			}
		}
	}
	if x.everything {
		r.why("other files can see everywhere what changed in", path)
	}
	// Its own declarations could be part of one in a third file.
	if joined := r.joined()[path]; joined != nil {
		for path := range joined.Keys() {
			x.added(path)
		}
	}
}

// added is for a file that shares a declaration with one that has changed.
func (x *spread) added(path tspath.PathKey) {
	if x.r.program.GetSourceFileByPath(path) != nil {
		x.again[path] = true
		x.change(path, whole)
	}
}

// follow goes on from file to file until nothing else changes. The names in edited
// can be the same as before, but no name in others is.
func (x *spread) follow(edited, others []*ast.SourceFile, gone []tspath.PathKey) {
	for _, path := range gone {
		x.change(path, whole) // A file can still name one that isn't in the program any more.
	}
	if !x.look(slices.Concat(edited, others)) {
		x.everything = true
		return
	}
	for _, file := range edited {
		x.visit(file.PathKey())
	}
	for _, file := range others {
		x.visit(file.PathKey())
		x.change(file.PathKey(), whole)
	}
	if !x.r.made && !x.everything && len(edited) == 1 && len(others) == 0 && len(gone) == 0 && x.sameCalls(edited[0]) {
		return
	}
	for len(x.queue) > 0 && !x.everything {
		var uses []use
		var files []*ast.SourceFile
		queue := x.queue
		x.queue = nil
		slices.Sort(queue)
		queue = slices.Compact(queue)
		for _, path := range queue {
			uses = append(uses, x.uses(path)...)
		}
		for _, use := range uses {
			files = append(files, x.r.program.GetSourceFileByPath(use.user))
		}
		if !x.look(files) {
			x.rest(uses)
			return
		}
		for _, use := range uses {
			x.visit(use.user)
			if use.star {
				for name := range x.changes[use.path] {
					if name != declared && name != ast.InternalSymbolNameDefault && !strings.HasPrefix(name, inner) {
						x.change(use.user, name)
					}
				}
			}
			x.update(use.user)
		}
		for _, path := range queue {
			x.update(path) // A file can export itself, as in `export * as Session from "./session"`.
		}
		if len(x.queue) == 0 {
			// A type that wasn't written can name one in a file that this one doesn't
			// import. That could have changed after this file.
			for path := range x.needs {
				x.update(path)
			}
		}
	}
	x.r.why("looked at "+strconv.Itoa(len(x.looks))+" files, work "+strconv.Itoa(x.watch.Work()), "")
}

// uses lists the files that take a changed name from this one.
func (x *spread) uses(path tspath.PathKey) (uses []use) {
	for user := range x.s.referencedMap.getReferencedBy(path) {
		if star := x.r.takes(user, map[tspath.PathKey]bool{path: true}, true); star || x.sees(user, path) {
			uses = append(uses, use{user, path, star})
		}
	}
	return uses
}

// rest leaves the files that take a changed name, and all that use one of those,
// even through others. No change can get any further, and finding them takes no
// time.
func (x *spread) rest(uses []use) {
	for path := range x.needs {
		x.update(path)
	}
	for _, path := range x.queue {
		uses = append(uses, x.uses(path)...)
	}
	reached := map[tspath.PathKey]bool{}
	for _, use := range uses {
		if x.s.reach(use.user, reached, x.global) {
			x.everything = true
		}
	}
	var files []*ast.SourceFile
	for path := range reached {
		files = append(files, x.r.program.GetSourceFileByPath(path))
	}
	x.leave(files)
}

// update finds the names in a file that need a changed one.
func (x *spread) update(path tspath.PathKey) {
	for name, needs := range x.needs[path] {
		if x.changes[path][name] {
			continue
		}
		for need := range needs {
			if x.differs(need) {
				x.change(path, name)
				break
			}
		}
	}
}

// differs says whether what a name needs in another file has changed.
func (x *spread) differs(need string) bool {
	path, name, _ := strings.Cut(need, "\x00")
	names := x.changes[tspath.PathKey(path)]
	if len(names) == 0 {
		return false
	}
	name, unsure := strings.CutPrefix(name, perhaps)
	return names[whole] || names[name] || name == whole || !unsure && x.needs[tspath.PathKey(path)][name] == nil
}

// sees says whether a file takes a changed name from another one.
func (x *spread) sees(user, path tspath.PathKey) bool {
	r, file := x.r, x.r.program.GetSourceFileByPath(user)
	var names []string
	for name := range x.changes[path] {
		if name != declared && !strings.HasPrefix(name, inner) {
			names = append(names, name)
		}
	}
	if len(names) == 0 || file == nil {
		return false
	}
	modules := map[tspath.PathKey]bool{path: true}
	if x.changes[path][whole] || ast.IsSourceFileJS(file) || r.takes(user, modules, false) || r.imports(file, modules, names) || escapes(file.Text(), names) {
		return true
	}
	// The names that a file takes from a namespace are in its text.
	direct := false
	for _, specifier := range file.Imports() {
		if r.leads(file, specifier, modules) {
			direct = true
			if namespace(specifier.Parent) != "" && slices.ContainsFunc(names, func(name string) bool { return hasWord(file.Text(), name) }) {
				return true
			}
		}
	}
	return !direct // A reference without an import could be for anything.
}

// onlyNames says whether a file uses a namespace only as in `space.name`. Then
// the names that it uses are in its text.
func (r *Repeat) onlyNames(file *ast.SourceFile, space string) bool {
	if file.LanguageVariant == core.LanguageVariantJSX {
		// An element such as <p> can use React without naming it.
		o := r.program.Options()
		for _, factory := range []string{"React", o.ReactNamespace, o.JsxFactory, o.JsxFragmentFactory} {
			if root, _, _ := strings.Cut(factory, "."); root == space {
				return false
			}
		}
		if strings.Contains(file.Text(), "@jsx") {
			return false
		}
	}
	var other func(*ast.Node) bool
	other = func(node *ast.Node) bool {
		if ast.IsIdentifier(node) && node.Text() == space && !ofMember(node) {
			switch of := node.Parent; of.Kind {
			case ast.KindPropertyAccessExpression, ast.KindQualifiedName, ast.KindNamespaceImport:
				return false
			case ast.KindImportSpecifier:
				return of.Name() == node // Otherwise this is a name in another module.
			}
			return true
		}
		return node.ForEachChild(other)
	}
	return !file.AsNode().ForEachChild(other)
}

// hasWord says whether a text has a name that isn't part of a longer one.
func hasWord(text, name string) bool {
	for from := 0; ; from++ {
		at := strings.Index(text[from:], name)
		if at < 0 {
			return false
		}
		from += at
		if end := from + len(name); (from == 0 || !letter(text[from-1])) && (end == len(text) || !letter(text[end])) {
			return true
		}
	}
}

// escapes says whether a text has an escape such as \u0061 for a character in one
// of some names.
func escapes(text string, names []string) bool {
	for {
		at := strings.Index(text, "\\u")
		if at < 0 {
			return false
		}
		text = strings.TrimPrefix(text[at+2:], "{")
		end := 0
		for end < len(text) && end < 6 && strings.IndexByte("0123456789abcdefABCDEF", text[end]) >= 0 {
			end++
		}
		// There are four digits if there are no brackets.
		for _, digits := range []string{text[:end], text[:min(end, 4)]} {
			if code, err := strconv.ParseUint(digits, 16, 32); err == nil && slices.ContainsFunc(names, func(name string) bool { return strings.ContainsRune(name, rune(code)) }) {
				return true
			}
		}
	}
}

// leads says whether a module specifier in a file stands for one of some modules.
func (r *Repeat) leads(file *ast.SourceFile, specifier *ast.Node, modules map[tspath.PathKey]bool) bool {
	found := false
	r.modules(file, specifier, func(path tspath.PathKey) { found = found || modules[path] })
	return found
}

// modules gives the path of the file that a module specifier stands for.
func (r *Repeat) modules(file *ast.SourceFile, specifier *ast.Node, give func(tspath.PathKey)) {
	if to := r.program.GetResolvedModuleFromModuleSpecifier(file, specifier); to != nil && to.IsResolved() {
		r.stands(to, give)
	}
}

// imports says whether a file imports one of some names from one of some modules,
// or exports one again. It compares the names and not the text, which can have
// an escape such as "\x61".
func (r *Repeat) imports(file *ast.SourceFile, modules map[tspath.PathKey]bool, names []string) bool {
	for _, specifier := range file.Imports() {
		var list *ast.Node
		found := false
		switch from := specifier.Parent; from.Kind {
		case ast.KindExportDeclaration:
			list = from.AsExportDeclaration().ExportClause
		case ast.KindImportDeclaration:
			if clause := from.AsImportDeclaration().ImportClause; clause != nil {
				list = clause.AsImportClause().NamedBindings
				found = clause.Name() != nil && slices.Contains(names, ast.InternalSymbolNameDefault)
			}
		}
		if list != nil && (ast.IsNamedImports(list) || ast.IsNamedExports(list)) {
			for _, element := range list.Elements() {
				found = found || slices.Contains(names, element.PropertyNameOrName().Text())
			}
		}
		if found && r.leads(file, specifier, modules) {
			return true
		}
	}
	return false
}

// takes says whether a file uses one of some modules as a whole, or adds to one.
// With star, it says whether the file exports all of the names in one again.
func (r *Repeat) takes(user tspath.PathKey, modules map[tspath.PathKey]bool, star bool) bool {
	file := r.program.GetSourceFileByPath(user)
	if file == nil {
		return false
	}
	is := func(specifier *ast.Node) bool { return r.leads(file, specifier, modules) }
	_, jsx := r.program.GetJSXRuntimeImportSpecifier(user)
	helpers := r.program.GetImportHelpersImportSpecifier(user)
	if !star && (jsx != nil && is(jsx) || helpers != nil && is(helpers)) {
		return true
	}
	for _, name := range file.ModuleAugmentations {
		if !star && ast.IsStringLiteral(name) && is(name) {
			return true
		}
	}
	common := false
	for path := range modules {
		if to := r.program.GetSourceFileByPath(path); to != nil && !star {
			common = common || r.allIsDefault(to)
		}
	}
	for _, specifier := range file.Imports() {
		var names *ast.Node // what the file takes
		again, whole := false, false
		switch from := specifier.Parent; from.Kind {
		case ast.KindExportDeclaration:
			names = from.AsExportDeclaration().ExportClause
			again = names == nil
		case ast.KindImportDeclaration:
			clause := from.AsImportDeclaration().ImportClause
			if clause == nil {
				continue
			}
			names = clause.AsImportClause().NamedBindings
			whole = common && clause.Name() != nil
			if names == nil && !whole {
				continue // It only has the default export.
			}
		}
		if names != nil && common && (ast.IsNamedImports(names) || ast.IsNamedExports(names)) {
			for _, element := range names.Elements() {
				whole = whole || element.PropertyNameOrName().Text() == ast.InternalSymbolNameDefault
			}
		}
		if whole && !star && is(specifier) {
			return true
		} else if whole && names == nil {
			continue
		}
		// The names in the file itself are no help if it is one of the modules.
		if again == star && (names == nil || names.Kind != ast.KindNamedImports && names.Kind != ast.KindNamedExports) && is(specifier) &&
			(names == nil || names.Kind != ast.KindNamespaceImport || modules[user] || common && hasWord(file.Text(), "default") || !r.onlyNames(file, names.Name().Text())) {
			return true
		}
	}
	return false
}

// addWrong also checks files again whose errors could name something that isn't
// part of a declaration, such as a line number in a changed file. Go keeps those
// errors, and prints the old line.
func (r *Repeat) addWrong(s *snapshot, edited []*ast.SourceFile, again, global map[tspath.PathKey]bool) {
	var wrong []tspath.PathKey
	r.old.snap.semanticDiagnosticsPerFile.Range(func(path tspath.PathKey, list *DiagnosticsOrBuildInfoDiagnosticsWithFileName) bool {
		if len(list.diagnostics) > 0 && !again[path] {
			wrong = append(wrong, path)
		}
		return true
	})
	if len(wrong) == 0 {
		return
	}
	reached, adds := map[tspath.PathKey]bool{}, false
	for _, file := range edited {
		// Any file can have an error that names something global.
		adds = s.reach(file.PathKey(), reached, global) || adds
		adds = adds || len(r.old.program.GetSourceFileByPath(file.PathKey()).ModuleAugmentations) > 0
	}
	for path := range reached {
		// If `declare module` conflicts with a declaration, both files have errors.
		file := r.program.GetSourceFileByPath(path)
		adds = adds || file != nil && len(file.ModuleAugmentations) > 0
	}
	for _, path := range wrong {
		// Loading again can also change the order of files, and with it the order
		// of the types in a message.
		if r.made || adds || reached[path] {
			again[path] = true
		}
	}
}
