// Command check type checks TypeScript files one program at a time and prints
// every error, in the form that the translated compiler prints them too.
//
//	check LIBS OPTIONS FILE...
//	check LIBS OPTIONS @LIST
package main

import (
	"context"
	"errors"
	"fmt"
	"os"
	"strings"
	"time"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/compiler"
	"github.com/microsoft/TypeScript/tsc/internal/contentmapper"
	"github.com/microsoft/TypeScript/tsc/internal/core"
	"github.com/microsoft/TypeScript/tsc/internal/diagnostics"
	"github.com/microsoft/TypeScript/tsc/internal/parser"
	"github.com/microsoft/TypeScript/tsc/internal/tsoptions"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
	"github.com/microsoft/TypeScript/tsc/internal/vfs"
)

// disk is just enough of a file system to check files that are on disk.
type disk struct{}

func (disk) CaseSensitivity() tspath.CaseSensitivity { return tspath.CaseSensitive }
func (disk) FileExists(path tspath.RootedFilePath) bool {
	s, err := os.Stat(string(path))
	return err == nil && !s.IsDir()
}
func (disk) ReadFile(path tspath.RootedFilePath) (string, bool) {
	b, err := os.ReadFile(string(path))
	return strings.TrimPrefix(string(b), "\ufeff"), err == nil
}
func (disk) DirectoryExists(path tspath.RootedDirectoryPath) bool {
	s, err := os.Stat(string(path))
	return err == nil && s.IsDir()
}
func (disk) GetAccessibleEntries(path tspath.RootedDirectoryPath) vfs.Entries { return vfs.Entries{} }
func (disk) Stat(path tspath.RootedPath) vfs.FileInfo                         { return nil }
func (disk) Realpath(path tspath.RootedPath) tspath.RootedPath                { return path }

var errReadOnly = errors.New("read only")

func (disk) WriteFile(path tspath.RootedFilePath, data string) error  { return errReadOnly }
func (disk) AppendFile(path tspath.RootedFilePath, data string) error { return errReadOnly }
func (disk) Remove(path tspath.RootedPath) error                      { return errReadOnly }
func (disk) Chtimes(path tspath.RootedPath, aTime time.Time, mTime time.Time) error {
	return errReadOnly
}

// host parses each library file once for all programs.
type host struct {
	libs  tspath.RootedDirectoryPath
	files map[string]*ast.SourceFile
}

func (h *host) FS() vfs.FS                                     { return disk{} }
func (h *host) DefaultLibraryPath() tspath.RootedDirectoryPath { return h.libs }
func (h *host) Trace(msg *diagnostics.Message, args ...any)    {}
func (h *host) GetSourceFile(opts ast.SourceFileParseOptions) *ast.SourceFile {
	name := string(opts.FileName)
	lib := strings.HasPrefix(name, string(h.libs))
	if lib && h.files[name] != nil {
		return h.files[name]
	}
	text, ok := disk{}.ReadFile(opts.FileName)
	if !ok {
		return nil
	}
	f := parser.ParseSourceFile(opts, text, core.EnsureScriptKindFromFileName(opts.FileName))
	if lib {
		h.files[name] = f
	}
	return f
}
func (h *host) GetContentMappedSourceFiles(opts ast.SourceFileParseOptions, mapper *contentmapper.Mapper) (contentmapper.SourceFiles, error) {
	return contentmapper.SourceFiles{}, contentmapper.ErrProjectUnavailable
}
func (h *host) ContentMapperProject() contentmapper.Project { return nil }
func (h *host) GetResolvedProjectReference(fileName tspath.RootedFilePath, path tspath.PathKey) *tsoptions.ParsedCommandLine {
	return nil
}

func options(names string) *core.CompilerOptions {
	o := &core.CompilerOptions{NoEmit: core.TSTrue, SkipLibCheck: core.TSTrue, Target: core.ScriptTargetESNext, Module: core.ModuleKindESNext}
	for _, n := range strings.Split(names, ",") {
		switch n {
		case "strict":
			o.Strict = core.TSTrue
		case "loose":
			o.Strict = core.TSFalse
		case "libcheck":
			o.SkipLibCheck = core.TSFalse
		case "unused":
			o.NoUnusedLocals = core.TSTrue
			o.NoUnusedParameters = core.TSTrue
		}
	}
	return o
}

func show(d *ast.Diagnostic, depth int) {
	name := ""
	if d.File() != nil {
		name = string(d.File().FileName())
		name = name[strings.LastIndexByte(name, '/')+1:]
	}
	fmt.Printf("%s%s %d-%d %d %s\n", strings.Repeat("  ", depth), name, d.Pos(), d.End(), d.Code(), d.String())
	for _, c := range d.MessageChain() {
		show(c, depth+1)
	}
	for _, c := range d.RelatedInformation() {
		show(c, depth+2)
	}
}

func main() {
	if len(os.Args) < 4 {
		fmt.Fprintln(os.Stderr, "usage: check LIBS OPTIONS FILE...")
		os.Exit(2)
	}
	h := &host{libs: tspath.RootedDirectoryPathFromAbsolute(os.Args[1]), files: map[string]*ast.SourceFile{}}
	opts := options(os.Args[2])
	files := os.Args[3:]
	if strings.HasPrefix(files[0], "@") {
		list, err := os.ReadFile(files[0][1:])
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		files = strings.Fields(string(list))
	}
	ctx := context.Background()
	for _, f := range files {
		path := tspath.RootedFilePathFromAbsolute(f)
		config := tsoptions.NewParsedCommandLine(opts, []tspath.RootedFilePath{path}, nil, tspath.RootedDirectoryPathFromAbsolute("/"), tspath.CaseSensitive)
		p := compiler.NewProgram(compiler.ProgramOptions{
			ProgramConfig: compiler.ProgramConfig{Config: config, SingleThreaded: core.TSTrue},
			ProgramHosts:  compiler.ProgramHosts{Host: h},
		})
		fmt.Printf("== %s\n", f)
		for _, d := range p.GetProgramDiagnostics() {
			show(d, 0)
		}
		for _, d := range p.GetSyntacticDiagnostics(ctx, nil) {
			show(d, 0)
		}
		for _, d := range p.GetGlobalDiagnostics(ctx) {
			show(d, 0)
		}
		for _, d := range p.GetSemanticDiagnostics(ctx, nil) {
			show(d, 0)
		}
	}
}
