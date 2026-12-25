#pragma once

#include "model.hpp"

#include <optional>
#include <vector>

// The formulas of all cells by position, and the steps that they share.
struct Sheet {
    std::vector<std::optional<Formula>> formulas{columns * rows};
    std::vector<Step> steps;

    std::optional<Formula> find(Cell cell) const;
    void set(Cell cell, Formula formula);
};

// Number the cells from 0, by column and then by row.
std::size_t position(Cell cell);

Cell cell_at(std::size_t position);
