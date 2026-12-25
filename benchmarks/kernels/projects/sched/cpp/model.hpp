#pragma once

#include <cstddef>
#include <string_view>
#include <vector>

// A job waits until all the jobs named in after have finished.
struct Job {
    std::size_t line;
    std::string_view name;
    int minutes;
    std::vector<std::string_view> after;
};

// Everything from the file. Times are minutes since the first midnight.
struct Project {
    int start;
    std::size_t workers;
    std::vector<Job> jobs;
};

// One job on one worker. Jobs and workers count from 0.
struct Run {
    std::size_t job;
    std::size_t worker;
    int start;
    int end;
};

// What is wrong with a line. The last four come with a job name.
enum class Reason {
    UnknownEntry,
    LateSetting,
    RepeatedSetting,
    BadStart,
    BadWorkers,
    TooManyJobs,
    BadJob,
    BadName,
    BadDuration,
    TooManyDependencies,
    BadDependency,
    RepeatedJob,
    UnknownJob,
    SelfDependency,
    Stuck,
};

// A line, counted from 1, and what is wrong with it.
struct Bad {
    std::size_t line;
    Reason reason;
    std::string_view name = {};
};
