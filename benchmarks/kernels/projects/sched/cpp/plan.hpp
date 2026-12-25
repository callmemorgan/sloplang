#pragma once

#include "model.hpp"

#include <vector>

// Go through the clock from one end to the next. Return the runs in the order of their starts.
std::vector<Run> plan(const Project &project, const std::vector<std::vector<std::size_t>> &needs);
