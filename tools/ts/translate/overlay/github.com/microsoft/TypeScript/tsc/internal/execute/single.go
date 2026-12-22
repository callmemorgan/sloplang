package execute

import (
	"context"

	"github.com/microsoft/TypeScript/tsc/internal/collections"
	"github.com/microsoft/TypeScript/tsc/internal/core"
	"github.com/microsoft/TypeScript/tsc/internal/execute/tsc"
	"github.com/microsoft/TypeScript/tsc/internal/tsoptions"
)

// Watch and build mode need processes that stay alive, so they are left out.
func createWatcher(sys tsc.System, config *tsoptions.ParsedCommandLine, options *core.CompilerOptions, raw *collections.OrderedMap[string, any], report tsc.DiagnosticReporter, summary tsc.DiagnosticsReporter, testing tsc.CommandLineTesting) *Watcher {
	panic("watch mode is not supported")
}

func tscBuildCompilation(ctx context.Context, sys tsc.System, build *tsoptions.ParsedBuildCommandLine, testing tsc.CommandLineTesting) tsc.CommandLineResult {
	panic("build mode is not supported")
}

// An incremental program compiles from scratch and writes no .tsbuildinfo.
func performIncrementalCompilation(ctx context.Context, sys tsc.System, config *tsoptions.ParsedCommandLine, report tsc.DiagnosticReporter, summary tsc.DiagnosticsReporter, cache tsoptions.ExtendedConfigCache, times *tsc.CompileTimes, testing tsc.CommandLineTesting) tsc.CommandLineResult {
	return performCompilation(ctx, sys, config, report, summary, cache, times, testing)
}

func (w *Watcher) start(ctx context.Context) {}
