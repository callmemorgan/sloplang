#include "reader.hpp"

#include "clock.hpp"

#include <algorithm>
#include <optional>
#include <utility>

// Split a text at every separator.
static std::vector<std::string_view> split(std::string_view text, char separator) {
    std::vector<std::string_view> parts;
    std::size_t at = 0;
    while (at <= text.size()) {
        auto end = std::min(text.find(separator, at), text.size());
        parts.push_back(text.substr(at, end - at));
        at = end + 1;
    }
    return parts;
}

// Settings come before the first job, and each one comes only once.
static std::expected<void, Bad> check_setting(std::size_t line, std::size_t jobs, bool repeated) {
    if (jobs > 0) {
        return std::unexpected(Bad{line, Reason::LateSetting});
    }
    if (repeated) {
        return std::unexpected(Bad{line, Reason::RepeatedSetting});
    }
    return {};
}

// Read a line such as start 8:30.
static std::expected<int, Bad> read_start(std::size_t line,
                                          const std::vector<std::string_view> &fields) {
    auto start = fields.size() == 2 ? read_time(fields[1]) : std::nullopt;
    if (!start) {
        return std::unexpected(Bad{line, Reason::BadStart});
    }
    return *start;
}

// Read a line such as workers 3. The number is a single digit.
static std::expected<std::size_t, Bad> read_workers(std::size_t line,
                                                    const std::vector<std::string_view> &fields) {
    if (fields.size() != 2 || fields[1].size() != 1 || fields[1][0] < '1' || fields[1][0] > '9') {
        return std::unexpected(Bad{line, Reason::BadWorkers});
    }
    return fields[1][0] - '0';
}

// Check that a job name has 1 to 12 lowercase letters.
static bool is_name(std::string_view text) {
    return !text.empty() && text.size() <= 12 &&
           std::ranges::all_of(text, [](char c) { return c >= 'a' && c <= 'z'; });
}

// Read the list of names at the end of a job line. It can be missing.
static std::expected<std::vector<std::string_view>, Bad>
read_names(std::size_t line, const std::vector<std::string_view> &fields) {
    if (fields.size() == 3) {
        return {};
    }
    auto names = split(fields[4], ',');
    if (names.size() > 10) {
        return std::unexpected(Bad{line, Reason::TooManyDependencies});
    }
    if (!std::ranges::all_of(names, is_name)) {
        return std::unexpected(Bad{line, Reason::BadDependency});
    }
    return names;
}

// Read a line such as job test 20m after build,docs.
static std::expected<Job, Bad> read_job(std::size_t line,
                                        const std::vector<std::string_view> &fields) {
    if (fields.size() != 3 && (fields.size() != 5 || fields[3] != "after")) {
        return std::unexpected(Bad{line, Reason::BadJob});
    }
    if (!is_name(fields[1])) {
        return std::unexpected(Bad{line, Reason::BadName});
    }
    auto minutes = read_duration(fields[2]);
    if (!minutes) {
        return std::unexpected(Bad{line, Reason::BadDuration});
    }
    auto after = read_names(line, fields);
    if (!after) {
        return std::unexpected(after.error());
    }
    return Job{line, fields[1], *minutes, *std::move(after)};
}

std::expected<Project, Bad> read_project(std::string_view src) {
    std::optional<int> start;
    std::optional<std::size_t> workers;
    std::vector<Job> jobs;
    std::size_t line = 0;
    for (auto text : split(src, '\n')) {
        ++line;
        if (text.empty() || text.starts_with('#')) {
            continue;
        }
        auto fields = split(text, ' ');
        if (fields[0] == "start") {
            if (auto checked = check_setting(line, jobs.size(), start.has_value()); !checked) {
                return std::unexpected(checked.error());
            }
            auto found = read_start(line, fields);
            if (!found) {
                return std::unexpected(found.error());
            }
            start = *found;
        } else if (fields[0] == "workers") {
            if (auto checked = check_setting(line, jobs.size(), workers.has_value()); !checked) {
                return std::unexpected(checked.error());
            }
            auto found = read_workers(line, fields);
            if (!found) {
                return std::unexpected(found.error());
            }
            workers = *found;
        } else if (fields[0] == "job") {
            if (jobs.size() == 200) {
                return std::unexpected(Bad{line, Reason::TooManyJobs});
            }
            auto job = read_job(line, fields);
            if (!job) {
                return std::unexpected(job.error());
            }
            jobs.push_back(*std::move(job));
        } else {
            return std::unexpected(Bad{line, Reason::UnknownEntry});
        }
    }
    return Project{start.value_or(0), workers.value_or(1), std::move(jobs)};
}
