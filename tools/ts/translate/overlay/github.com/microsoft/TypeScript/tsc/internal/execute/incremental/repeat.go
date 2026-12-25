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
	failed  bool                     // the copies failed, so the program does the work itself
	whole   bool                     // every file has its errors, so this can be saved
	keys    map[tspath.PathKey][]int // see compiler.Found
	claims  compiler.Claims
	globals []*ast.Diagnostic
	joins   map[tspath.PathKey]*collections.Set[tspath.PathKey] // see joined
	apart   map[*ast.SourceFile]bool                            // see contained
	noting  bool                                                // SLOP_STATE_WHY is 2
	notes   string                                              // for that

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
		signature:          version, // Not known yet.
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
	found, ok := r.program.CheckInCopies(ctx, files, nil, func(w *ast.ReplyWriter, mine []*ast.SourceFile) {
		defer r.program.Alone()()
		for _, file := range mine {
			w.Int(numbers[file])
			r.writeReferences(w, numbers, r.references(file))
		}
		w.Int(0)
	}, func(reply *ast.ReplyReader) {
		for i := reply.Int(); i > 0; i = reply.Int() {
			r.readReferences(reply, files[i-1])
		}
	})
	if !ok {
		r.failed = true
		return
	}
	// Without Settled, checking only some of the files could give other errors.
	r.globals, r.whole, r.Checked = found.Globals, len(found.Globals) == 0 && found.Settled, len(files)
	r.keys, r.claims = found.Keys, compiler.Claims{}
	r.claims.Add(found.Claims)
	for _, file := range files {
		r.snap.fileInfos.Store(file.PathKey(), r.describe(file))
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

func (r *Repeat) readReferences(reply *ast.ReplyReader, file *ast.SourceFile) {
	n := reply.Int()
	if n == 0 {
		r.snap.referencedMap.references.Delete(file.PathKey())
		return
	}
	refs := collections.NewSetWithSizeHint[tspath.PathKey](n)
	for ; n > 0; n-- {
		if i := reply.Int(); i > 0 {
			refs.Add(r.program.GetSourceFiles()[i-1].PathKey())
		} else {
			refs.Add(tspath.PathKey(reply.Text()))
		}
	}
	r.snap.referencedMap.storeReferences(file.PathKey(), refs)
}

// With more files to check than this, it takes less time to share them between
// copies.
const mostChecked = 48

func (r *Repeat) next(ctx context.Context) {
	files := r.program.GetSourceFiles()
	replies, ok := slop.Copies(1, func(int) string { return r.plan(ctx) })
	if !ok {
		slop.Restart()
	}
	old := r.old
	r.old = nil
	reply := &ast.ReplyReader{Reply: replies[0], Files: files}
	if r.globals = reply.Diagnostics(); len(r.globals) > 0 {
		return
	}
	r.whole = true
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
		r.readReferences(reply, files[i-1])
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
	var left []*ast.SourceFile
	for i := reply.Int(); i > 0; i = reply.Int() {
		left = append(left, files[i-1])
		again[files[i-1]] = true
	}
	r.Signatures = reply.Int()
	keys := map[tspath.PathKey][]int{}
	elsewhere, claims, settled := r.program.Settled(reply, keys)
	slop.Asked = append(slop.Asked, reply.Text()...)
	if notes := reply.Text(); notes != "" {
		os.Stderr.WriteString(notes)
	}
	if !settled {
		slop.Restart()
	}
	if len(left) > 0 {
		found, ok := r.program.CheckInCopies(ctx, left, []map[tspath.PathKey][]int{keys, old.keys}, nil, nil)
		if !ok || !found.Settled {
			slop.Restart()
		}
		for _, file := range left {
			r.store(file, found.Errors[file])
		}
		maps.Copy(keys, found.Keys)
		claims = append(claims, found.Claims...)
	}
	if !compiler.Agree(elsewhere, keys, old.keys) || !old.claims.Add(claims) {
		slop.Restart()
	}
	r.keys, r.claims = old.keys, old.claims
	maps.Copy(r.keys, keys)
	r.Checked = len(again)
	// The declarations of an affected file can differ from the last ones too.
	for file := range again {
		info, _ := r.snap.fileInfos.Load(file.PathKey())
		next := *info
		if next.signature = signatures[file]; next.signature == "" {
			next.signature = next.version
		}
		r.snap.fileInfos.Store(file.PathKey(), &next)
	}
	for _, file := range files {
		list, _ := r.snap.semanticDiagnosticsPerFile.Load(file.PathKey())
		if !again[file] && len(list.diagnostics) > 0 {
			r.snap.semanticDiagnosticsPerFile.Store(file.PathKey(), repopulateDiagnosticsOfFile(list, r.program, file))
		}
	}
}

// plan runs in a copy. The reply has the errors of a new checker, the changed
// references and signatures, the errors of the files that this copy checked, the
// files that others should check, the descriptions written, what the watch
// noticed, the questions to the disk and notes for SLOP_STATE_WHY=2.
func (r *Repeat) plan(ctx context.Context) string {
	r.noting = os.Getenv("SLOP_STATE_WHY") == "2"
	p, old := r.program, r.old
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

	// First find the files that differ, and in what.
	s := &snapshot{options: p.Options()}
	everything := false
	var edited []*ast.SourceFile // with a new text, so the declarations may be the same
	var moved []tspath.PathKey   // with other references or another format
	global := map[tspath.PathKey]bool{}
	again := map[tspath.PathKey]bool{} // to check again, with all files that use them
	alone := map[tspath.PathKey]bool{} // to check again without those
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
			differs := !next.Equals(refs)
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
				w.Int(numbers[file])
				r.writeReferences(w, numbers, next)
				refs = next
			}
			if !known {
				// Files that use a new one have other references too, or a new text.
				everything = everything || info.affectsGlobalScope || r.contained(file)
				alone[path] = true
			} else if info.affectsGlobalScope != was.affectsGlobalScope {
				everything = true
			} else if info.impliedNodeFormat != was.impliedNodeFormat || same && differs {
				moved = append(moved, path)
				r.why("other references", path)
			} else if !same {
				edited = append(edited, file)
			}
		}
		if refs != nil {
			s.referencedMap.storeReferences(path, refs)
		}
		if was, known := old.snap.fileInfos.Load(path); known && was.affectsGlobalScope {
			global[path] = true
		}
	}
	w.Int(0)
	if r.made {
		// The first of several files decides what the type of a global variable
		// is, and the members of a union have the order of their files.
		for _, file := range shifted(old.program, p) {
			moved = append(moved, file.PathKey())
			r.why("another place", file.PathKey())
		}
		// Without its text, an old file only matters if it was global. The files
		// that used it have changed too.
		old.snap.fileInfos.Range(func(path tspath.PathKey, was *FileInfo) bool {
			if p.GetSourceFileByPath(path) == nil {
				file := old.program.GetSourceFileByPath(path)
				everything = everything || was.affectsGlobalScope
				if file != nil && len(file.ModuleAugmentations) > 0 {
					watch.Pause(func() { everything = old.contained(file) || everything })
				}
			}
			return true
		})
	}

	// Then find what that affects. A type can name another one that has changed
	// inside, so all files count that use a file with new declarations, even
	// through others. If one of those declares something global, every file does.
	checked := map[*ast.SourceFile][]*ast.Diagnostic{}
	written := 0
	for _, file := range p.WrongFromTheStart() {
		alone[file.PathKey()] = true
		r.why("an error from the start", file.PathKey())
	}
	for _, path := range moved {
		everything = s.reach(path, again, global) || r.contained(p.GetSourceFileByPath(path)) || everything
	}
	for _, file := range edited {
		path := file.PathKey()
		apart := r.contained(file)
		if was := old.program.GetSourceFileByPath(path); len(was.ModuleAugmentations) > 0 {
			watch.Pause(func() { apart = old.contained(was) || apart })
		}
		if everything {
			break
		} else if again[path] {
			continue
		}
		alone[path] = true
		users := map[tspath.PathKey]bool{}
		all := s.reach(path, users, global)
		if len(users) == 1 && !all && !apart {
			continue
		}
		signature, names, ok := "", []string(nil), false
		if len(edited) <= mostChecked && !file.IsDeclarationFile && !ast.IsJsonSourceFile(file) {
			// Check the file before anything else, as in an ordinary run.
			checked[file] = watch.Check(ctx, file)
			was, _ := old.snap.fileInfos.Load(path)
			signature = writeVisible(ctx, p, file)
			before := was.signature
			written++
			if before == was.version {
				watch.Pause(func() {
					before = writeVisible(ctx, old.program, old.program.GetSourceFileByPath(path))
				})
				written++
			}
			names, ok = changedNames(before, signature)
			r.why("changed "+strings.Join(names, ", ")+" in", path)
			ok = ok && !slices.Contains(names, declared)
		}
		if ok {
			everything = r.affect(s, path, names, users, again, alone, global)
		} else {
			everything = s.reach(path, again, global) || apart
		}
		w.Int(numbers[file])
		w.Text(signature)
	}
	w.Int(0)
	maps.Copy(again, alone)
	if !everything {
		r.addWrong(s, edited, again, global)
	}

	if everything {
		r.why("everything", "")
	}
	var todo, left []*ast.SourceFile
	for _, file := range files {
		if everything || again[file.PathKey()] {
			todo = append(todo, file)
		}
	}
	for _, file := range todo {
		list, ok := checked[file]
		if !ok && len(todo) > mostChecked {
			left = append(left, file)
			continue
		} else if !ok {
			list = watch.Check(ctx, file)
		}
		w.Int(numbers[file])
		w.Diagnostics(list)
	}
	w.Int(0)
	for _, file := range left {
		w.Int(numbers[file])
	}
	w.Int(0)
	w.Int(written)
	watch.Write(ctx, w)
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

// affect finds what some exports of a file can change: files that mention one of
// the names, and all that use these. The other users got to the declarations in
// this file through other names. It says whether all files count.
func (r *Repeat) affect(s *snapshot, path tspath.PathKey, names []string, users, again, alone, global map[tspath.PathKey]bool) (everything bool) {
	if len(names) == 0 {
		return false
	}
	// The modules that have the same names, because of `export *`.
	same := map[tspath.PathKey]bool{path: true}
	for queue := []tspath.PathKey{path}; len(queue) > 0; {
		next := queue[0]
		queue = queue[1:]
		for user := range s.referencedMap.getReferencedBy(next) {
			if !same[user] && r.takes(user, same, true) {
				same[user] = true
				queue = append(queue, user)
			}
		}
	}
	if edited := r.program.GetSourceFileByPath(path); r.takes(path, same, false) || r.imports(edited, same, names) {
		// The file can export what it takes from itself under a name that didn't
		// change, as in `export * as Session from "./session"`.
		r.why("this takes itself:", path)
		return s.reach(path, again, global)
	}
	for user := range users {
		file := r.program.GetSourceFileByPath(user)
		if user == path || again[user] || file == nil {
			continue
		}
		// Nothing refers to the names in a `declare module "x"` by a file.
		found := same[user] && len(file.AmbientModuleNames)+len(file.ModuleAugmentations) > 0 || ast.IsSourceFileJS(file) ||
			escapes(file.Text(), names) || r.takes(user, same, false) || r.imports(file, same, names)
		for _, name := range names {
			switch name {
			case ast.InternalSymbolNameExportStar, ast.InternalSymbolNameModuleExports:
				found = true
			case ast.InternalSymbolNameDefault, ast.InternalSymbolNameExportEquals:
				// An import gives this another name.
				refs, _ := s.referencedMap.getReferences(user)
				found = found || refs != nil && refs.Has(path)
			default:
				found = found || hasWord(file.Text(), name)
			}
		}
		if found {
			r.why("a changed name could count in", user)
			everything = s.reach(user, again, global) || everything
		} else if same[user] {
			alone[user] = true // Two modules could now have the same name for it.
			everything = everything || global[user] && len(file.GlobalExports) > 0
		}
	}
	return everything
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
	to := r.program.GetResolvedModuleFromModuleSpecifier(file, specifier)
	if to == nil || !to.IsResolved() {
		return false
	}
	found := false
	r.stands(to, func(path tspath.PathKey) { found = found || modules[path] })
	return found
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
	// The default export of a CommonJS module can be all of it, and so can that of
	// a declaration file.
	common := false
	for path := range modules {
		if to := r.program.GetSourceFileByPath(path); to != nil && !star {
			common = common || to.IsDeclarationFile || ast.IsSourceFileJS(to) || r.program.GetImpliedNodeFormatForEmit(to) == core.ModuleKindCommonJS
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
