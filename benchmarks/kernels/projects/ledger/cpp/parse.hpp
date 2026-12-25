#pragma once

#include "model.hpp"

#include <expected>
#include <string_view>

// Read a line that holds an operation.
std::expected<Operation, Reason> read_operation(std::string_view line);
