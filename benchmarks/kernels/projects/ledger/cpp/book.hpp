#pragma once

#include "model.hpp"

#include <expected>

// Carry out an operation. One that fails changes nothing.
std::expected<void, Reason> apply(Book &book, const Operation &operation);
