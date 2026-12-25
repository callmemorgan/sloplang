#pragma once

#include "model.hpp"
#include "store.hpp"

#include <expected>
#include <vector>

// Work out every cell that is set, by column and then by row.
std::expected<std::vector<Entry>, CellError> evaluate(const Sheet &sheet);
