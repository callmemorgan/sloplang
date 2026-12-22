package execute

import (
	"context"

	"github.com/microsoft/TypeScript/tsc/internal/collections"
	"github.com/microsoft/TypeScript/tsc/internal/core"
	"github.com/microsoft/TypeScript/tsc/internal/execute/tsc"
	"github.com/microsoft/TypeScript/tsc/internal/tsoptions"
)

// Watch mode needs a process that stays alive, so it is left out.
func createWatcher(sys tsc.System, config *tsoptions.ParsedCommandLine, options *core.CompilerOptions, raw *collections.OrderedMap[string, any], report tsc.DiagnosticReporter, summary tsc.DiagnosticsReporter, testing tsc.CommandLineTesting) *Watcher {
	panic("watch mode is not supported")
}

func (w *Watcher) start(ctx context.Context) {}
