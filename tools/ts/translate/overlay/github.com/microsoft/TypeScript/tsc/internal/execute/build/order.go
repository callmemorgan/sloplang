package build

import (
	"context"
	"strings"
	"time"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/core"
	"github.com/microsoft/TypeScript/tsc/internal/diagnostics"
	"github.com/microsoft/TypeScript/tsc/internal/execute/tsc"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
)

func (o *Orchestrator) Watch(ctx context.Context) { panic("watch mode is not supported") }

// The original reports each project from another goroutine as soon as it is
// built. With one thread, every project is built before the first report.
func (o *Orchestrator) buildOrCleanOrder(order []*BuildTask) *OrchestratorResult {
	time.Precise()
	if !o.opts.Command.BuildOptions.Clean.IsTrue() && o.opts.Command.BuildOptions.Verbose.IsTrue() {
		o.createBuilderStatusReporter(nil)(ast.NewCompilerDiagnostic(
			diagnostics.Projects_in_this_build_Colon_0,
			strings.Join(core.Map(order, func(task *BuildTask) string {
				return "\r\n    * " + o.relativeFileName(task.config)
			}), ""),
		))
	}
	result := &OrchestratorResult{}
	if len(o.errors) == 0 {
		result.Statistics.Projects = len(order)
		schedule := o.scheduleOrder
		if len(order) != len(o.order) {
			schedule = o.computeScheduleOrder(order)
		}
		o.rangeTasks(schedule, func(path tspath.PathKey, task *BuildTask) { o.buildOrCleanProject(task, path) })
		for _, task := range order {
			task.report(o, task.path, result)
		}
	} else {
		result.Result.Status = tsc.ExitStatusProjectReferenceCycle_OutputsSkipped
		report := o.createDiagnosticReporter(nil)
		for _, err := range o.errors {
			report(err)
		}
		result.Errors = o.errors
	}
	result.report(o)
	return result
}
