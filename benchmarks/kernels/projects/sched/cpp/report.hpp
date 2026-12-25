#pragma once

#include "model.hpp"

#include <vector>

// Print a line for each run. Then print the end of the last one and the sum of all durations.
void report(const Project &project, const std::vector<Run> &runs);
