use crate::model::{COLUMNS, Cell, Formula, ROWS, Step};

// The formulas of all cells by position, and the steps that they share.
pub struct Sheet {
    pub formulas: Vec<Option<Formula>>,
    pub steps: Vec<Step>,
}

// Number the cells from 0, by column and then by row.
pub fn position(cell: Cell) -> usize {
    usize::from(cell.column - b'A') * ROWS + cell.row - 1
}

pub fn cell_at(position: usize) -> Cell {
    Cell {
        column: b'A' + (position / ROWS) as u8,
        row: position % ROWS + 1,
    }
}

impl Sheet {
    pub fn new() -> Sheet {
        Sheet {
            formulas: vec![None; COLUMNS * ROWS],
            steps: Vec::new(),
        }
    }

    pub fn find(&self, cell: Cell) -> Option<Formula> {
        self.formulas[position(cell)]
    }

    pub fn set(&mut self, cell: Cell, formula: Formula) {
        self.formulas[position(cell)] = Some(formula);
    }
}
