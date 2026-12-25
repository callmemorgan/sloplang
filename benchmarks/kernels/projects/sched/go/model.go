package main

// A job waits until all the jobs named in after have finished.
type Job struct {
	line    int
	name    string
	minutes int
	after   []string
}

// Everything from the file. Times are minutes since the first midnight.
type Project struct {
	start   int
	workers int
	jobs    []Job
}

// One job on one worker. Jobs and workers count from 0.
type Run struct {
	job    int
	worker int
	start  int
	end    int
}

// What is wrong with a line. The last four come with a job name.
type Reason int

const (
	UnknownEntry Reason = iota
	LateSetting
	RepeatedSetting
	BadStart
	BadWorkers
	TooManyJobs
	BadJob
	BadName
	BadDuration
	TooManyDependencies
	BadDependency
	RepeatedJob
	UnknownJob
	SelfDependency
	Stuck
)

// A line, counted from 1, and what is wrong with it.
type Bad struct {
	line   int
	reason Reason
	name   string
}
