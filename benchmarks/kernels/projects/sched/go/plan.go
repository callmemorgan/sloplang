package main

import "math"

// What every worker and every job is doing. A busy worker has a run.
type State struct {
	workers  []*Run
	started  []bool
	finished []bool
}

// Make a state in which every worker is free and no job has started.
func idle(project Project) State {
	return State{
		workers:  make([]*Run, project.workers),
		started:  make([]bool, len(project.jobs)),
		finished: make([]bool, len(project.jobs)),
	}
}

// Find the free worker with the lowest number.
func findWorker(workers []*Run) (int, bool) {
	for i, run := range workers {
		if run == nil {
			return i, true
		}
	}
	return 0, false
}

// Start the ready jobs in the order of the file until no worker is free.
func startJobs(project Project, needs [][]int, now int, state *State, runs []Run) []Run {
	for i, job := range project.jobs {
		if state.started[i] || !isReady(needs[i], state.finished) {
			continue
		}
		worker, ok := findWorker(state.workers)
		if !ok {
			break
		}
		run := Run{i, worker, now, now + job.minutes}
		state.workers[worker] = &run
		state.started[i] = true
		runs = append(runs, run)
	}
	return runs
}

// Find the earliest end of the running jobs. There has to be one.
func nextEnd(workers []*Run) int {
	end := math.MaxInt
	for _, run := range workers {
		if run != nil {
			end = min(end, run.end)
		}
	}
	return end
}

// Finish the jobs that end now and free their workers. Return the number of these jobs.
func finishJobs(now int, state *State) int {
	count := 0
	for i, run := range state.workers {
		if run != nil && run.end == now {
			state.finished[run.job] = true
			state.workers[i] = nil
			count++
		}
	}
	return count
}

// Go through the clock from one end to the next. Return the runs in the order of their starts.
func plan(project Project, needs [][]int) []Run {
	var runs []Run
	state := idle(project)
	now := project.start
	left := len(project.jobs)
	for left > 0 {
		runs = startJobs(project, needs, now, &state, runs)
		now = nextEnd(state.workers)
		left -= finishJobs(now, &state)
	}
	return runs
}
