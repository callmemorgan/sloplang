#include "graph.hpp"

#include <algorithm>
#include <optional>
#include <utility>

// Find the first job with this name.
static std::optional<std::size_t> find(const std::vector<Job> &jobs, std::string_view name) {
    for (std::size_t i = 0; i < jobs.size(); ++i) {
        if (jobs[i].name == name) {
            return i;
        }
    }
    return std::nullopt;
}

// Report the first job whose name an earlier job already has.
static std::expected<void, Bad> check_names(const std::vector<Job> &jobs) {
    for (std::size_t i = 0; i < jobs.size(); ++i) {
        if (find(jobs, jobs[i].name) != i) {
            return std::unexpected(Bad{jobs[i].line, Reason::RepeatedJob, jobs[i].name});
        }
    }
    return {};
}

// Turn the dependencies of one job into job numbers.
static std::expected<std::vector<std::size_t>, Bad> find_needs(const std::vector<Job> &jobs,
                                                               std::size_t job) {
    std::vector<std::size_t> needs;
    for (auto name : jobs[job].after) {
        auto need = find(jobs, name);
        if (!need) {
            return std::unexpected(Bad{jobs[job].line, Reason::UnknownJob, name});
        }
        if (*need == job) {
            return std::unexpected(Bad{jobs[job].line, Reason::SelfDependency, name});
        }
        needs.push_back(*need);
    }
    return needs;
}

bool is_ready(const std::vector<std::size_t> &needs, const std::vector<bool> &finished) {
    return std::ranges::all_of(needs, [&](std::size_t need) { return finished[need]; });
}

// Find the first job that is part of a cycle or has to wait for one.
static std::optional<std::size_t> find_stuck(const std::vector<std::vector<std::size_t>> &needs) {
    std::vector<bool> finished(needs.size());
    // Each round finishes at least one more job, unless only stuck ones are left.
    for (std::size_t round = 0; round < needs.size(); ++round) {
        for (std::size_t i = 0; i < needs.size(); ++i) {
            if (is_ready(needs[i], finished)) {
                finished[i] = true;
            }
        }
    }
    for (std::size_t i = 0; i < needs.size(); ++i) {
        if (!finished[i]) {
            return i;
        }
    }
    return std::nullopt;
}

std::expected<std::vector<std::vector<std::size_t>>, Bad> link_jobs(const std::vector<Job> &jobs) {
    if (auto checked = check_names(jobs); !checked) {
        return std::unexpected(checked.error());
    }
    std::vector<std::vector<std::size_t>> needs;
    for (std::size_t i = 0; i < jobs.size(); ++i) {
        auto found = find_needs(jobs, i);
        if (!found) {
            return std::unexpected(found.error());
        }
        needs.push_back(*std::move(found));
    }
    if (auto job = find_stuck(needs)) {
        return std::unexpected(Bad{jobs[*job].line, Reason::Stuck, jobs[*job].name});
    }
    return needs;
}
