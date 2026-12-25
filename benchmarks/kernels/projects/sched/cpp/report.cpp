#include "report.hpp"

#include "clock.hpp"

#include <algorithm>
#include <print>

void report(const Project &project, const std::vector<Run> &runs) {
    int end = project.start, work = 0;
    for (const Run &run : runs) {
        std::println("{} to {} on worker {}: {}", show_time(run.start), show_time(run.end),
                     run.worker + 1, project.jobs[run.job].name);
        end = std::max(end, run.end);
        work += run.end - run.start;
    }
    std::println("done at {} after {} of work", show_time(end), show_duration(work));
}
