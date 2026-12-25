package main

// Find the first job with this name.
func find(jobs []Job, name string) (int, bool) {
	for i, job := range jobs {
		if job.name == name {
			return i, true
		}
	}
	return 0, false
}

// Report the first job whose name an earlier job already has.
func checkNames(jobs []Job) error {
	for i, job := range jobs {
		if first, _ := find(jobs, job.name); first != i {
			return Bad{line: job.line, reason: RepeatedJob, name: job.name}
		}
	}
	return nil
}

// Turn the dependencies of one job into job numbers.
func findNeeds(jobs []Job, job int) ([]int, error) {
	var needs []int
	for _, name := range jobs[job].after {
		need, ok := find(jobs, name)
		if !ok {
			return nil, Bad{line: jobs[job].line, reason: UnknownJob, name: name}
		}
		if need == job {
			return nil, Bad{line: jobs[job].line, reason: SelfDependency, name: name}
		}
		needs = append(needs, need)
	}
	return needs, nil
}

// Check whether all of these dependencies have finished.
func isReady(needs []int, finished []bool) bool {
	for _, need := range needs {
		if !finished[need] {
			return false
		}
	}
	return true
}

// Find the first job that is part of a cycle or has to wait for one.
func findStuck(needs [][]int) (int, bool) {
	finished := make([]bool, len(needs))
	// Each round finishes at least one more job, unless only stuck ones are left.
	for range needs {
		for i := range needs {
			if isReady(needs[i], finished) {
				finished[i] = true
			}
		}
	}
	for i := range needs {
		if !finished[i] {
			return i, true
		}
	}
	return 0, false
}

// Check all names and return the numbers of the jobs that each job depends on.
func linkJobs(jobs []Job) ([][]int, error) {
	if err := checkNames(jobs); err != nil {
		return nil, err
	}
	var needs [][]int
	for i := range jobs {
		found, err := findNeeds(jobs, i)
		if err != nil {
			return nil, err
		}
		needs = append(needs, found)
	}
	if job, stuck := findStuck(needs); stuck {
		return nil, Bad{line: jobs[job].line, reason: Stuck, name: jobs[job].name}
	}
	return needs, nil
}
