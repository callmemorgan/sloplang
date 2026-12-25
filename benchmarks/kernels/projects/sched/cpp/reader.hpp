#pragma once

#include "model.hpp"

#include <expected>
#include <string_view>

// Read the whole file. The first bad line stops the reader.
std::expected<Project, Bad> read_project(std::string_view src);
