#include "store.hpp"

std::size_t position(Cell cell) { return (cell.column - 'A') * rows + cell.row - 1; }

Cell cell_at(std::size_t position) {
    return {static_cast<char>('A' + position / rows), position % rows + 1};
}

std::optional<Formula> Sheet::find(Cell cell) const { return formulas[position(cell)]; }

void Sheet::set(Cell cell, Formula formula) { formulas[position(cell)] = formula; }
