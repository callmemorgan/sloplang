package main

// The formulas of all cells by position, and the steps that they share.
type Sheet struct {
	formulas [columns * rows]*Formula
	steps    []Step
}

// Number the cells from 0, by column and then by row.
func position(cell Cell) int {
	return int(cell.column-'A')*rows + cell.row - 1
}

func cellAt(position int) Cell {
	return Cell{byte('A' + position/rows), position%rows + 1}
}

func (sheet *Sheet) find(cell Cell) *Formula {
	return sheet.formulas[position(cell)]
}

func (sheet *Sheet) set(cell Cell, formula Formula) {
	sheet.formulas[position(cell)] = &formula
}
