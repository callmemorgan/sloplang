#pragma once

#include "model.hpp"

#include <ostream>
#include <span>

std::ostream &operator<<(std::ostream &out, const TextError &error);
std::ostream &operator<<(std::ostream &out, const CellError &error);

void show_entries(std::span<const Entry> entries);
