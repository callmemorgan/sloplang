package main

import (
	"fmt"
	"io"
	"os"
)

// Say what is wrong.
func (bad Bad) Error() string {
	texts := [...]string{
		UnknownEntry:        "expected start, workers or job",
		LateSetting:         "settings must come before the first job",
		RepeatedSetting:     "repeated setting",
		BadStart:            "expected start H:MM",
		BadWorkers:          "expected workers N, with N from 1 to 9",
		TooManyJobs:         "more than 200 jobs",
		BadJob:              "expected job NAME DURATION or job NAME DURATION after NAMES",
		BadName:             "bad job name",
		BadDuration:         "bad duration",
		TooManyDependencies: "more than 10 dependencies",
		BadDependency:       "bad dependency name",
		RepeatedJob:         "repeated job " + bad.name,
		UnknownJob:          "unknown job " + bad.name,
		SelfDependency:      "job " + bad.name + " depends on itself",
		Stuck:               "job " + bad.name + " can never start",
	}
	return fmt.Sprintf("line %d: %s", bad.line, texts[bad.reason])
}

// Read, check, plan and print. Nothing is printed before the whole file is fine.
func run(src string) error {
	project, err := readProject(src)
	if err != nil {
		return err
	}
	needs, err := linkJobs(project.jobs)
	if err != nil {
		return err
	}
	runs := plan(project, needs)
	report(project, runs)
	return nil
}

func main() {
	src, err := io.ReadAll(os.Stdin)
	if err != nil {
		panic(err)
	}
	if err := run(string(src)); err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
}
