package main

import "fmt"

// Print a line for each run. Then print the end of the last one and the sum of all durations.
func report(project Project, runs []Run) {
	end, work := project.start, 0
	for _, run := range runs {
		name := project.jobs[run.job].name
		fmt.Printf("%s to %s on worker %d: %s\n", showTime(run.start), showTime(run.end), run.worker+1, name)
		end = max(end, run.end)
		work += run.end - run.start
	}
	fmt.Printf("done at %s after %s of work\n", showTime(end), showDuration(work))
}
