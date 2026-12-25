package main

import "strings"

// Settings come before the first job, and each one comes only once.
func checkSetting(line, jobs int, repeated bool) error {
	if jobs > 0 {
		return Bad{line: line, reason: LateSetting}
	}
	if repeated {
		return Bad{line: line, reason: RepeatedSetting}
	}
	return nil
}

// Read a line such as start 8:30.
func readStart(line int, fields []string) (int, error) {
	if len(fields) != 2 {
		return 0, Bad{line: line, reason: BadStart}
	}
	start, ok := readTime(fields[1])
	if !ok {
		return 0, Bad{line: line, reason: BadStart}
	}
	return start, nil
}

// Read a line such as workers 3. The number is a single digit.
func readWorkers(line int, fields []string) (int, error) {
	if len(fields) != 2 || len(fields[1]) != 1 || fields[1][0] < '1' || fields[1][0] > '9' {
		return 0, Bad{line: line, reason: BadWorkers}
	}
	return int(fields[1][0] - '0'), nil
}

// Check that a job name has 1 to 12 lowercase letters.
func isName(text string) bool {
	for _, c := range text {
		if c < 'a' || c > 'z' {
			return false
		}
	}
	return len(text) > 0 && len(text) <= 12
}

// Read the list of names at the end of a job line. It can be missing.
func readNames(line int, fields []string) ([]string, error) {
	if len(fields) == 3 {
		return nil, nil
	}
	names := strings.Split(fields[4], ",")
	if len(names) > 10 {
		return nil, Bad{line: line, reason: TooManyDependencies}
	}
	for _, name := range names {
		if !isName(name) {
			return nil, Bad{line: line, reason: BadDependency}
		}
	}
	return names, nil
}

// Read a line such as job test 20m after build,docs.
func readJob(line int, fields []string) (Job, error) {
	if len(fields) != 3 && (len(fields) != 5 || fields[3] != "after") {
		return Job{}, Bad{line: line, reason: BadJob}
	}
	if !isName(fields[1]) {
		return Job{}, Bad{line: line, reason: BadName}
	}
	minutes, ok := readDuration(fields[2])
	if !ok {
		return Job{}, Bad{line: line, reason: BadDuration}
	}
	after, err := readNames(line, fields)
	if err != nil {
		return Job{}, err
	}
	return Job{line, fields[1], minutes, after}, nil
}

// Read the whole file. The first bad line stops the reader.
func readProject(src string) (Project, error) {
	project := Project{start: 0, workers: 1}
	hasStart, hasWorkers := false, false
	for i, text := range strings.Split(src, "\n") {
		line := i + 1
		if text == "" || text[0] == '#' {
			continue
		}
		fields := strings.Split(text, " ")
		switch fields[0] {
		case "start":
			if err := checkSetting(line, len(project.jobs), hasStart); err != nil {
				return Project{}, err
			}
			start, err := readStart(line, fields)
			if err != nil {
				return Project{}, err
			}
			project.start = start
			hasStart = true
		case "workers":
			if err := checkSetting(line, len(project.jobs), hasWorkers); err != nil {
				return Project{}, err
			}
			workers, err := readWorkers(line, fields)
			if err != nil {
				return Project{}, err
			}
			project.workers = workers
			hasWorkers = true
		case "job":
			if len(project.jobs) == 200 {
				return Project{}, Bad{line: line, reason: TooManyJobs}
			}
			job, err := readJob(line, fields)
			if err != nil {
				return Project{}, err
			}
			project.jobs = append(project.jobs, job)
		default:
			return Project{}, Bad{line: line, reason: UnknownEntry}
		}
	}
	return project, nil
}
