#include "plan.hpp"

#include "graph.hpp"

#include <algorithm>
#include <limits>
#include <optional>

// What every worker and every job is doing. A busy worker has a run.
struct State {
    std::vector<std::optional<Run>> workers;
    std::vector<bool> started;
    std::vector<bool> finished;
};

// Make a state in which every worker is free and no job has started.
static State idle(const Project &project) {
    return State{
        std::vector<std::optional<Run>>(project.workers),
        std::vector<bool>(project.jobs.size()),
        std::vector<bool>(project.jobs.size()),
    };
}

// Find the free worker with the lowest number.
static std::optional<std::size_t> find_worker(const std::vector<std::optional<Run>> &workers) {
    for (std::size_t i = 0; i < workers.size(); ++i) {
        if (!workers[i]) {
            return i;
        }
    }
    return std::nullopt;
}

// Start the ready jobs in the order of the file until no worker is free.
static void start_jobs(const Project &project, const std::vector<std::vector<std::size_t>> &needs,
                       int now, State &state, std::vector<Run> &runs) {
    for (std::size_t i = 0; i < project.jobs.size(); ++i) {
        if (state.started[i] || !is_ready(needs[i], state.finished)) {
            continue;
        }
        auto worker = find_worker(state.workers);
        if (!worker) {
            return;
        }
        Run run{i, *worker, now, now + project.jobs[i].minutes};
        state.workers[*worker] = run;
        state.started[i] = true;
        runs.push_back(run);
    }
}

// Find the earliest end of the running jobs. There has to be one.
static int next_end(const std::vector<std::optional<Run>> &workers) {
    int end = std::numeric_limits<int>::max();
    for (const auto &run : workers) {
        if (run) {
            end = std::min(end, run->end);
        }
    }
    return end;
}

// Finish the jobs that end now and free their workers. Return the number of these jobs.
static std::size_t finish_jobs(int now, State &state) {
    std::size_t count = 0;
    for (auto &worker : state.workers) {
        if (worker && worker->end == now) {
            state.finished[worker->job] = true;
            worker.reset();
            ++count;
        }
    }
    return count;
}

std::vector<Run> plan(const Project &project, const std::vector<std::vector<std::size_t>> &needs) {
    std::vector<Run> runs;
    State state = idle(project);
    int now = project.start;
    std::size_t left = project.jobs.size();
    while (left > 0) {
        start_jobs(project, needs, now, state, runs);
        now = next_end(state.workers);
        left -= finish_jobs(now, state);
    }
    return runs;
}
