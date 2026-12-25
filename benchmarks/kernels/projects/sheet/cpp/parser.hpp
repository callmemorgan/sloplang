#pragma once

#include "model.hpp"
#include "store.hpp"

#include <expected>
#include <string_view>

// Read the whole text and stop at the first mistake.
std::expected<Sheet, TextError> parse(std::string_view src);
