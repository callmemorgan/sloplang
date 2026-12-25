use crate::model::{Cell, CellError, Entry, Failure, Operator, Step};
use crate::store::{Sheet, cell_at, position};

// How far the work on a cell is. A cell that isn't set stays new.
#[derive(Clone, Copy)]
enum Progress {
    New,
    Started,
    Done(i64),
}

// A formula at work. The steps before next are done.
struct Frame {
    cell: Cell,
    next: usize,
    end: usize,
}

// Combine two operands. Division rounds toward zero.
fn calculate(op: Operator, a: i64, b: i64) -> Result<i64, Failure> {
    let n = match op {
        Operator::Add => a.checked_add(b),
        Operator::Subtract => a.checked_sub(b),
        Operator::Multiply => a.checked_mul(b),
        Operator::Divide if b == 0 => return Err(Failure::DivisionByZero),
        Operator::Divide => a.checked_div(b),
    };
    n.ok_or(Failure::ResultTooBig)
}

// The progress of all cells by position, and the operands of the formulas at work.
struct Machine {
    progress: Vec<Progress>,
    operands: Vec<i64>,
}

impl Machine {
    fn pop(&mut self) -> i64 {
        self.operands.pop().expect("every step finds its operands")
    }

    // Load the value of a cell, or 0 if it isn't set. Return its frame if it isn't known yet.
    fn load(&mut self, sheet: &Sheet, cell: Cell) -> Result<Option<Frame>, Failure> {
        match self.progress[position(cell)] {
            Progress::Done(value) => self.operands.push(value),
            Progress::Started => return Err(Failure::DependsOnItself),
            Progress::New => match sheet.find(cell) {
                Some(formula) => {
                    return Ok(Some(Frame {
                        cell,
                        next: formula.start,
                        end: formula.end,
                    }));
                }
                None => self.operands.push(0),
            },
        }
        Ok(None)
    }

    // Run a formula until it ends or needs a cell that isn't known yet. Return that cell's frame.
    fn run(&mut self, sheet: &Sheet, frame: &mut Frame) -> Result<Option<Frame>, Failure> {
        while frame.next < frame.end {
            match sheet.steps[frame.next] {
                Step::Push(n) => self.operands.push(n),
                Step::Load(cell) => {
                    let needed = self.load(sheet, cell)?;
                    if needed.is_some() {
                        return Ok(needed);
                    }
                }
                Step::Apply(op) => {
                    let b = self.pop();
                    let a = self.pop();
                    self.operands.push(calculate(op, a, b)?);
                }
            }
            frame.next += 1;
        }
        Ok(None)
    }

    // Work out a cell and all that it needs. A list holds the frames, as chains can be very long.
    fn work_out(&mut self, sheet: &Sheet, first: Frame) -> Result<(), CellError> {
        let mut frames = vec![first];
        while let Some(mut frame) = frames.pop() {
            let cell = frame.cell;
            self.progress[position(cell)] = Progress::Started;
            match self.run(sheet, &mut frame) {
                Ok(Some(needed)) => {
                    frames.push(frame);
                    frames.push(needed);
                }
                Ok(None) => self.progress[position(cell)] = Progress::Done(self.pop()),
                Err(failure) => return Err(CellError { cell, failure }),
            }
        }
        Ok(())
    }
}

// Work out every cell that is set, by column and then by row.
pub fn evaluate(sheet: &Sheet) -> Result<Vec<Entry>, CellError> {
    let mut machine = Machine {
        progress: vec![Progress::New; sheet.formulas.len()],
        operands: Vec::new(),
    };
    let mut entries = Vec::new();
    for (i, formula) in sheet.formulas.iter().enumerate() {
        let cell = cell_at(i);
        if let (Some(formula), Progress::New) = (formula, machine.progress[i]) {
            let first = Frame {
                cell,
                next: formula.start,
                end: formula.end,
            };
            machine.work_out(sheet, first)?;
        }
        if let Progress::Done(value) = machine.progress[i] {
            entries.push(Entry { cell, value });
        }
    }
    Ok(entries)
}
