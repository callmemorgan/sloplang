#pragma once

#include "model.hpp"

#include <expected>
#include <vector>

// Check whether all of these dependencies have finished.
bool is_ready(const std::vector<std::size_t> &needs, const std::vector<bool> &finished);

// Check all names and return the numbers of the jobs that each job depends on.
std::expected<std::vector<std::vector<std::size_t>>, Bad> link_jobs(const std::vector<Job> &jobs);
