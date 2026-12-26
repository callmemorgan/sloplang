package execute

import (
	"context"
	"os"
	"slices"
	"strconv"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/compiler"
	"github.com/microsoft/TypeScript/tsc/internal/core"
	"github.com/microsoft/TypeScript/tsc/internal/execute/incremental"
	"github.com/microsoft/TypeScript/tsc/internal/execute/tsc"
	"github.com/microsoft/TypeScript/tsc/internal/tsoptions"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
	"slop"
)

// A run that only checks types can save its program for the next one. That one
// starts in Resume if nothing but source files has changed.

type savedRun struct {
	sys              tsc.System
	config           *tsoptions.ParsedCommandLine
	reportDiagnostic tsc.DiagnosticReporter
	reportSummary    tsc.DiagnosticsReporter
	program          *incremental.Repeat
	asked            []byte // what reading the settings asked the disk
}

var saved *savedRun

// Last says how the last run went, for tests.
var Last struct {
	Made, Saved, Ran    bool
	Checked, Signatures int
}

// repeatable leaves out everything that writes files or prints more than errors,
// and settings that need more than the source files.
func repeatable(config *tsoptions.ParsedCommandLine) bool {
	o := config.CompilerOptions()
	for _, on := range []core.Tristate{o.Composite, o.Incremental, o.Build, o.Watch, o.NoCheck, o.Declaration,
		o.Diagnostics, o.ExtendedDiagnostics, o.ListFiles, o.ListFilesOnly, o.ListEmittedFiles, o.ExplainFiles,
		o.TraceResolution, o.RunExternalCode, o.AssumeChangesOnlyAffectDirectDependencies} {
		if on.IsTrue() {
			return false
		}
	}
	return o.NoEmit.IsTrue() && !o.IsIncremental() && o.GenerateTrace == "" && o.PprofDir == "" && o.TsBuildInfoFile == "" &&
		len(config.ProjectReferences()) == 0 && len(config.ContentMappers()) == 0
}

// repeatHost reads changed files once and takes the others from the old program.
type repeatHost struct {
	compiler.CompilerHost
	old     *compiler.Program
	changed map[tspath.PathKey]bool
	read    map[tspath.PathKey]*ast.SourceFile
}

func (h *repeatHost) GetSourceFile(options ast.SourceFileParseOptions) *ast.SourceFile {
	file := h.read[options.PathKey]
	if file == nil && h.old != nil && !h.changed[options.PathKey] {
		if file = h.old.GetSourceFileByPath(options.PathKey); file != nil && file.ParseOptions() == options {
			slop.Ask('k', string(options.FileName), "")
			return file
		}
		file = nil
	}
	if file == nil || file.ParseOptions() != options {
		slop.Source = true
		file = h.CompilerHost.GetSourceFile(options)
		slop.Source = false
		if h.old != nil {
			h.read[options.PathKey] = file
		}
	}
	return file
}

// LoadsAlone says that copies of the program would have hardly anything to load.
func (h *repeatHost) LoadsAlone() bool { return h.old != nil }

func newRepeatHost(sys tsc.System, config *tsoptions.ParsedCommandLine, cache tsoptions.ExtendedConfigCache, old *compiler.Program) *repeatHost {
	return &repeatHost{
		CompilerHost: compiler.NewCachedFSCompilerHost(sys.FS(), sys.DefaultLibraryPath(), cache, getTraceFromSys(sys, config.Locale(), nil), nil),
		old:          old,
		changed:      map[tspath.PathKey]bool{},
		read:         map[tspath.PathKey]*ast.SourceFile{},
	}
}

// performRepeatable is performCompilation for a run that the user wants to save.
func performRepeatable(ctx context.Context, sys tsc.System, config *tsoptions.ParsedCommandLine, reportDiagnostic tsc.DiagnosticReporter, reportSummary tsc.DiagnosticsReporter, cache tsoptions.ExtendedConfigCache) tsc.CommandLineResult {
	asked := slop.Asked
	slop.Asked, slop.Globbing = nil, false
	program := compiler.NewProgram(compiler.ProgramOptions{Config: config, Host: newRepeatHost(sys, config, cache, nil)})
	saved = &savedRun{sys, config, reportDiagnostic, reportSummary, incremental.NewRepeat(program, nil, false), asked}
	return tsc.CommandLineResult{Status: saved.finish(true, nil)}
}

// covers says whether the list has a question about the text of each file.
func covers(asked []byte, files []string) bool {
	size := func(at int) int {
		return int(asked[at]) | int(asked[at+1])<<8 | int(asked[at+2])<<16 | int(asked[at+3])<<24
	}
	known := make(map[string]bool, len(files))
	for at := 0; at < len(asked); {
		path, answer := size(at+1), size(at+5)
		if kind := asked[at]; kind == 's' || kind == 'c' || kind == 'k' {
			known[string(asked[at+9:at+9+path])] = true
		}
		at += 9 + path + answer
	}
	return !slices.ContainsFunc(files, func(file string) bool { return !known[file] })
}

// finish reports the errors and saves the program. made says that all of the
// questions to the disk were asked again. Otherwise only the changed files were
// read.
func (s *savedRun) finish(made bool, changed []string) tsc.ExitStatus {
	result, _ := tsc.EmitAndReportStatistics(tsc.EmitInput{
		Sys:                s.sys,
		ProgramLike:        s.program,
		Program:            s.program.Program(),
		Config:             s.config,
		ReportDiagnostic:   s.reportDiagnostic,
		ReportErrorSummary: s.reportSummary,
		Writer:             s.sys.Writer(),
		CompileTimes:       &tsc.CompileTimes{},
	})
	asked := slop.Asked
	slop.Asked = nil
	Last.Made, Last.Checked, Last.Signatures, Last.Ran, Last.Saved = made, s.program.Checked, s.program.Signatures, s.program.Ran(), false
	if os.Getenv("SLOP_STATE_WHY") != "" {
		note := "state: checked " + strconv.Itoa(s.program.Checked) + " of " + strconv.Itoa(len(s.program.GetSourceFiles())) + " files"
		if !s.program.Whole() {
			note += ", not saved because checking only some of them could change the errors"
		}
		os.Stderr.WriteString(note + "\n")
	}
	// Without source files, a new checker would miss all global types.
	if !s.program.Whole() || len(s.program.GetSourceFiles()) == 0 {
		return result.Status
	}
	if made {
		asked = append(asked, s.asked...)
		changed = nil
		for _, file := range s.program.GetSourceFiles() {
			changed = append(changed, string(file.FileName()))
		}
	}
	// The next run would never notice a change in a file that is missing here.
	if !covers(asked, changed) {
		return result.Status
	}
	Last.Saved = slop.Save(asked, !made, int(result.Status))
	return result.Status
}

// Resume goes on from a saved program. It gives the exit status.
func Resume() int {
	s := saved
	slop.Out, slop.Asked = nil, nil
	var changed []string
	globs, made := false, false
	for text := slop.Changes(); text != ""; {
		end := 0
		for text[end] != 0 {
			end++
		}
		if text[0] == 's' {
			changed = append(changed, text[1:end])
		} else {
			globs = true
		}
		text = text[end+1:]
	}
	if globs {
		// A folder has other names in it. If the settings now give another list
		// of files, load the program again. An empty list has its own error.
		slop.Globbing = true
		again := s.config.ReloadFileNamesOfParsedCommandLine(s.sys.FS())
		slop.Globbing = false
		if !slices.Equal(again.FileNames(), s.config.FileNames()) {
			if len(again.FileNames()) == 0 || len(s.config.FileNames()) == 0 {
				slop.Restart()
			}
			s.config, made = again, true
		}
		s.asked = append(slices.Clone(slop.Asked), s.asked...)
	}
	old := s.program
	program := old.Program()
	host := newRepeatHost(s.sys, s.config, &tsc.ExtendedConfigCache{}, program)
	for _, name := range changed {
		host.changed[s.sys.FS().CaseSensitivity().PathKey(tspath.RootedPath(name))] = true
	}
	made = made || len(changed) > 200
	for _, name := range changed {
		if made {
			break
		}
		if next, ok := program.ReplaceFile(s.sys.FS().CaseSensitivity().PathKey(tspath.RootedPath(name)), host); ok {
			program = next
		} else {
			made = true
		}
	}
	if made {
		// The imports may differ, so load the program again. Files that are the
		// same keep their syntax trees. slop.Asked stays, because the host won't
		// read the changed files a second time.
		program = compiler.NewProgram(compiler.ProgramOptions{Config: s.config, Host: host})
	}
	if !made && program == old.Program() {
		// File contents were read again and must be saved even if the same
		// trees still describe them. In particular, keep watching these paths.
		old.Checked, old.Signatures = 0, 0
		return int(s.finish(false, changed))
	}
	if !globs && !made && len(changed) == 1 {
		if prior := old.Undo(program); prior != nil {
			s.program = prior
			return int(s.finish(false, changed))
		}
	}
	s.program = incremental.NewRepeat(program, old, made)
	status := s.finish(made, changed)
	if !Last.Saved && !s.program.Ran() {
		// A syntax error hides all others, so the old results stay the last ones.
		// This only matters in a test that keeps one process for all runs.
		s.program = old
	}
	return int(status)
}

func performCompilation(
	ctx context.Context,
	sys tsc.System,
	config *tsoptions.ParsedCommandLine,
	reportDiagnostic tsc.DiagnosticReporter,
	reportErrorSummary tsc.DiagnosticsReporter,
	extendedConfigCache tsoptions.ExtendedConfigCache,
	compileTimes *tsc.CompileTimes,
	testing tsc.CommandLineTesting,
) tsc.CommandLineResult {
	if testing == nil && slop.Wanted() && repeatable(config) {
		return performRepeatable(ctx, sys, config, reportDiagnostic, reportErrorSummary, extendedConfigCache)
	}
	contentMapperHost := tsc.NewContentMapperHost(ctx, sys, config.CompilerOptions())
	contentMapperProject := getContentMapperProject(contentMapperHost, config)
	if contentMapperProject != nil {
		defer contentMapperProject.Close()
	}
	host := compiler.NewCachedFSCompilerHost(
		sys.FS(),
		sys.DefaultLibraryPath(),
		extendedConfigCache,
		getTraceFromSys(sys, config.Locale(), testing),
		contentMapperProject,
	)

	tr := startTracingIfNeeded(sys, config, testing)

	parseStart := sys.Now()
	program := compiler.NewProgram(compiler.ProgramOptions{
		Config:  config,
		Host:    host,
		Tracing: tr,
	})
	compileTimes.ParseTime = sys.Now().Sub(parseStart)
	if contentMapperHost != nil {
		compileTimes.ContentMapperTimes = contentMapperHost.Timings()
	}
	result, _ := tsc.EmitAndReportStatistics(tsc.EmitInput{
		Sys:                sys,
		ProgramLike:        program,
		Program:            program,
		Config:             config,
		ReportDiagnostic:   reportDiagnostic,
		ReportErrorSummary: reportErrorSummary,
		Writer:             sys.Writer(),
		CompileTimes:       compileTimes,
		Testing:            testing,
		Tracing:            tr,
	})

	stopTracing(sys, tr)

	return tsc.CommandLineResult{
		Status: result.Status,
	}
}
