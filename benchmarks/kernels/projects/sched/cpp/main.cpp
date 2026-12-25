#include "graph.hpp"
#include "plan.hpp"
#include "reader.hpp"
#include "report.hpp"

#include <format>
#include <iostream>
#include <iterator>
#include <print>
#include <string>
#include <utility>

// Say what is wrong.
static std::string explain(const Bad &bad) {
    switch (bad.reason) {
    case Reason::UnknownEntry:
        return "expected start, workers or job";
    case Reason::LateSetting:
        return "settings must come before the first job";
    case Reason::RepeatedSetting:
        return "repeated setting";
    case Reason::BadStart:
        return "expected start H:MM";
    case Reason::BadWorkers:
        return "expected workers N, with N from 1 to 9";
    case Reason::TooManyJobs:
        return "more than 200 jobs";
    case Reason::BadJob:
        return "expected job NAME DURATION or job NAME DURATION after NAMES";
    case Reason::BadName:
        return "bad job name";
    case Reason::BadDuration:
        return "bad duration";
    case Reason::TooManyDependencies:
        return "more than 10 dependencies";
    case Reason::BadDependency:
        return "bad dependency name";
    case Reason::RepeatedJob:
        return std::format("repeated job {}", bad.name);
    case Reason::UnknownJob:
        return std::format("unknown job {}", bad.name);
    case Reason::SelfDependency:
        return std::format("job {} depends on itself", bad.name);
    case Reason::Stuck:
        return std::format("job {} can never start", bad.name);
    }
    std::unreachable();
}

// Read, check, plan and print. Nothing is printed before the whole file is fine.
static std::expected<void, Bad> run(std::string_view src) {
    auto project = read_project(src);
    if (!project) {
        return std::unexpected(project.error());
    }
    auto needs = link_jobs(project->jobs);
    if (!needs) {
        return std::unexpected(needs.error());
    }
    auto runs = plan(*project, *needs);
    report(*project, runs);
    return {};
}

int main() {
    const std::string src(std::istreambuf_iterator<char>(std::cin), {});
    if (auto done = run(src); !done) {
        std::println("line {}: {}", done.error().line, explain(done.error()));
        return 1;
    }
    return 0;
}
