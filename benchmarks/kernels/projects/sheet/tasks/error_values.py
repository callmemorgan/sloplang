"""Show an error in place of a cell's value instead of stopping, and count the errors."""

from ..cases import LARGEST, SMALLEST, WRONG, Stop, model as stop_at_first, parse, random_case as random_old_case

TASK = """
One bad cell shouldn't hide the rest of the sheet. If a cell can't be worked out, show an error in place of its value, as in `B2 = #div`, and go on. Every cell that is set gets its line, in the usual order.

A cell shows `#cycle` if its formula refers to the cell itself, directly or through the formulas of other cells. This comes first, whatever else is wrong with these formulas. Every cell that a formula mentions counts, even after a part that fails.

All other formulas are worked out in the same order as before and stop at their first failure:

- `#div` is a division by zero.
- `#big` is a result that doesn't fit.
- `#ref CELL` means that the formula got to a cell with an error. CELL is the one to look at: the cell that the formula got to or, if that cell shows `#ref` too, the cell named there. With `A1 = 1 / 0`, `B1 = A1` and `C1 = B1`, both B1 and C1 show `#ref A1`.

If any cells have errors, a last line `errors: N` counts them and the exit status is 2. Otherwise nothing changes. A mistake in the text still stops the program with the same message and exit status 1.
"""

SOLUTION = {
    "slop": r"""
=== eval.slop
<<<<<<<
use model.{Cell,CellError,Entry,Failure,Operator,Step}
=======
use model.{Cell,Entry,Failure,Operator,Step}
>>>>>>>
<<<<<<<
type Progress = New | Started | Done(i64)
=======
type Progress = New | Done(Result[i64,Failure])
>>>>>>>
<<<<<<<
type Machine = {progress:Vec[Progress],operands:Vec[i64]}

=======
type Machine = {progress:Vec[Progress],operands:Vec[i64]}

// The failure of a formula that uses a failed cell. It blames that cell or the one blamed there.
fn use_failed(cell:Cell,failure:Failure)->Failure = match failure {
  UsesFailed(blamed) => failure,
  DependsOnItself | DivisionByZero | ResultTooBig => UsesFailed(cell)
}

>>>>>>>
<<<<<<<
    Done(value) => m.operands.push(value),
    Started => { return Err(DependsOnItself) },
=======
    Done(result) => match result {
      Ok(value) => m.operands.push(value),
      Err(failure) => { return Err(use_failed(cell,failure)) }
    },
>>>>>>>
<<<<<<<
fn work_out(mut m:Machine,in sheet:Sheet,first:Frame)->Result[Unit,CellError] = {
=======
fn work_out(mut m:Machine,in sheet:Sheet,first:Frame)->Unit = {
>>>>>>>
<<<<<<<
    m.progress.set(position(frame.cell),Started)
=======
>>>>>>>
<<<<<<<
        None => m.progress.set(position(frame.cell),Done(m.operands.pop()))
      },
      Err(failure) => { return Err(CellError(frame.cell,failure)) }
    }
  }
  Ok()
}

// Work out every cell that is set, by column and then by row.
pub fn evaluate(in sheet:Sheet)->Result[Vec[Entry],CellError] = {
  let mut m=Machine(Vec[Progress](),Vec[i64]())
  for i in 0..sheet.formulas.len { m.progress.push(New) }
=======
        None => m.progress.set(position(frame.cell),Done(Ok(m.operands.pop())))
      },
      Err(failure) => {
        // The formulas that wait for this cell fail too, so nobody needs the operands.
        m.operands.clear()
        m.progress.set(position(frame.cell),Done(Err(failure)))
      }
    }
  }
}

// Check whether the formula of a cell leads back to the cell, directly or through other cells.
fn is_on_cycle(in sheet:Sheet,cell:Cell)->Bool = {
  let mut seen=Vec[Bool]()
  for i in 0..sheet.formulas.len { seen.push(false) }
  let mut waiting=Vec[Cell]()
  waiting.push(cell)
  let mut left=sheet.formulas.len+1
  while waiting.len>0 decreases left {
    left=left-1
    match find(sheet,waiting.pop()) {
      Some(formula) => {
        for i in formula.start..formula.end {
          match sheet.steps[i] {
            Load(next) => {
              if next==cell { return true }
              if !seen[position(next)] {
                seen.set(position(next),true)
                waiting.push(next)
              }
            },
            Push(n) => (),
            Apply(op) => ()
          }
        }
      },
      None => ()
    }
  }
  false
}

// Work out every cell that is set, by column and then by row. Cells on a cycle fail before that.
pub fn evaluate(in sheet:Sheet)->Vec[Entry] = {
  let mut m=Machine(Vec[Progress](),Vec[i64]())
  for i in 0..sheet.formulas.len {
    let on_cycle=is_on_cycle(sheet,cell_at(i))
    m.progress.push(if on_cycle then Done(Err(DependsOnItself)) else New)
  }
>>>>>>>
<<<<<<<
          work_out(mut m,sheet,Frame(cell,formula.start,formula.end))?
=======
          work_out(mut m,sheet,Frame(cell,formula.start,formula.end))
>>>>>>>
<<<<<<<
      New | Started => ()
    }
  }
  Ok(move(entries))
=======
      New => ()
    }
  }
  move(entries)
>>>>>>>
=== main.slop
<<<<<<<
use show.{show_cell_error,show_entries,show_text_error}

fn main(in src:[u8])->usize = match parse(src) {
  Ok(sheet) => match evaluate(sheet) {
    Ok(entries) => {
      show_entries(entries)
      0
    },
    Err(error) => {
      show_cell_error(error)
      1
    }
=======
use show.{show_entries,show_text_error}

fn main(in src:[u8])->usize = match parse(src) {
  Ok(sheet) => {
    let entries=evaluate(sheet)
    if show_entries(entries)>0 then 2 else 0
>>>>>>>
=== model.slop
<<<<<<<
// Why a formula has no value.
pub type Failure = DependsOnItself | DivisionByZero | ResultTooBig

pub type CellError = {cell:Cell,failure:Failure}

// The value of a cell that is set.
pub type Entry = {cell:Cell,value:i64}
=======
// Why a cell has no value. If a formula uses a failed cell, the failure holds the cell to blame.
pub type Failure = DependsOnItself | DivisionByZero | ResultTooBig | UsesFailed(Cell)

// A cell that is set, with its value or its failure.
pub type Entry = {cell:Cell,value:Result[i64,Failure]}
>>>>>>>
=== show.slop
<<<<<<<
use model.{Cell,CellError,Entry,Failure,Mistake,TextError,Token}
=======
use model.{Cell,Entry,Failure,Mistake,TextError,Token}
>>>>>>>
<<<<<<<
  DependsOnItself => print_bytes("depends on itself"),
  DivisionByZero => print_bytes("division by zero"),
  ResultTooBig => print_bytes("number too big")
}

pub fn show_cell_error(error:CellError)->Unit = {
  show_cell(error.cell)
  print_bytes(": ")
  show_failure(error.failure)
  print_bytes("\n")
}

pub fn show_entries(in entries:Vec[Entry])->Unit = {
=======
  DependsOnItself => print_bytes("#cycle"),
  DivisionByZero => print_bytes("#div"),
  ResultTooBig => print_bytes("#big"),
  UsesFailed(cell) => {
    print_bytes("#ref ")
    show_cell(cell)
  }
}

// Show all cells and how many of them failed, if any did. Return that number.
pub fn show_entries(in entries:Vec[Entry])->usize = {
  let mut failed=0
>>>>>>>
<<<<<<<
    print_num(entries[i].value)
  }
=======
    match entries[i].value {
      Ok(n) => write_num(n),
      Err(failure) => {
        show_failure(failure)
        failed=failed+1
      }
    }
    print_bytes("\n")
  }
  if failed>0 {
    print_bytes("errors: ")
    print_num(failed)
  }
  failed
>>>>>>>
""",
    "rs": r"""
=== eval.rs
<<<<<<<
use crate::model::{Cell, CellError, Entry, Failure, Operator, Step};
=======
use crate::model::{Cell, Entry, Failure, Operator, Step};
>>>>>>>
<<<<<<<
    Started,
    Done(i64),
=======
    Done(Result<i64, Failure>),
>>>>>>>
<<<<<<<
    n.ok_or(Failure::ResultTooBig)
}

=======
    n.ok_or(Failure::ResultTooBig)
}

// The failure of a formula that uses a failed cell. It blames that cell or the one blamed there.
fn use_failed(cell: Cell, failure: Failure) -> Failure {
    match failure {
        Failure::UsesFailed(_) => failure,
        _ => Failure::UsesFailed(cell),
    }
}

>>>>>>>
<<<<<<<
            Progress::Done(value) => self.operands.push(value),
            Progress::Started => return Err(Failure::DependsOnItself),
=======
            Progress::Done(Ok(value)) => self.operands.push(value),
            Progress::Done(Err(failure)) => return Err(use_failed(cell, failure)),
>>>>>>>
<<<<<<<
    fn work_out(&mut self, sheet: &Sheet, first: Frame) -> Result<(), CellError> {
        let mut frames = vec![first];
        while let Some(mut frame) = frames.pop() {
            let cell = frame.cell;
            self.progress[position(cell)] = Progress::Started;
=======
    fn work_out(&mut self, sheet: &Sheet, first: Frame) {
        let mut frames = vec![first];
        while let Some(mut frame) = frames.pop() {
            let current = position(frame.cell);
>>>>>>>
<<<<<<<
                Ok(None) => self.progress[position(cell)] = Progress::Done(self.pop()),
                Err(failure) => return Err(CellError { cell, failure }),
            }
        }
        Ok(())
=======
                Ok(None) => self.progress[current] = Progress::Done(Ok(self.pop())),
                Err(failure) => {
                    // The formulas that wait for this cell fail too, so nobody needs the operands.
                    self.operands.clear();
                    self.progress[current] = Progress::Done(Err(failure));
                }
            }
        }
>>>>>>>
<<<<<<<
// Work out every cell that is set, by column and then by row.
pub fn evaluate(sheet: &Sheet) -> Result<Vec<Entry>, CellError> {
=======
// Check whether the formula of a cell leads back to the cell, directly or through other cells.
fn is_on_cycle(sheet: &Sheet, cell: Cell) -> bool {
    let mut seen = vec![false; sheet.formulas.len()];
    let mut waiting = vec![cell];
    while let Some(current) = waiting.pop() {
        let Some(formula) = sheet.find(current) else {
            continue;
        };
        for step in &sheet.steps[formula.start..formula.end] {
            if let Step::Load(next) = *step {
                if next == cell {
                    return true;
                }
                if !seen[position(next)] {
                    seen[position(next)] = true;
                    waiting.push(next);
                }
            }
        }
    }
    false
}

// Work out every cell that is set, by column and then by row. Cells on a cycle fail before that.
pub fn evaluate(sheet: &Sheet) -> Vec<Entry> {
>>>>>>>
<<<<<<<
        operands: Vec::new(),
    };
=======
        operands: Vec::new(),
    };
    for (i, progress) in machine.progress.iter_mut().enumerate() {
        if is_on_cycle(sheet, cell_at(i)) {
            *progress = Progress::Done(Err(Failure::DependsOnItself));
        }
    }
>>>>>>>
<<<<<<<
            machine.work_out(sheet, first)?;
=======
            machine.work_out(sheet, first);
>>>>>>>
<<<<<<<
    Ok(entries)
=======
    entries
>>>>>>>
=== main.rs
<<<<<<<
    match eval::evaluate(&sheet) {
        Ok(entries) => show::show_entries(&entries),
        Err(error) => {
            println!("{error}");
            return ExitCode::FAILURE;
        }
=======
    if show::show_entries(&eval::evaluate(&sheet)) > 0 {
        return ExitCode::from(2);
>>>>>>>
=== model.rs
<<<<<<<
// Why a formula has no value.
=======
// Why a cell has no value. If a formula uses a failed cell, the failure holds the cell to blame.
#[derive(Clone, Copy)]
>>>>>>>
<<<<<<<
}

pub struct CellError {
    pub cell: Cell,
    pub failure: Failure,
}

// The value of a cell that is set.
pub struct Entry {
    pub cell: Cell,
    pub value: i64,
=======
    UsesFailed(Cell),
}

// A cell that is set, with its value or its failure.
pub struct Entry {
    pub cell: Cell,
    pub value: Result<i64, Failure>,
>>>>>>>
=== show.rs
<<<<<<<
use crate::model::{Cell, CellError, Entry, Failure, Mistake, TextError, Token};
=======
use crate::model::{Cell, Entry, Failure, Mistake, TextError, Token};
>>>>>>>
<<<<<<<
            Failure::DependsOnItself => write!(f, "depends on itself"),
            Failure::DivisionByZero => write!(f, "division by zero"),
            Failure::ResultTooBig => write!(f, "number too big"),
=======
            Failure::DependsOnItself => write!(f, "#cycle"),
            Failure::DivisionByZero => write!(f, "#div"),
            Failure::ResultTooBig => write!(f, "#big"),
            Failure::UsesFailed(cell) => write!(f, "#ref {cell}"),
>>>>>>>
<<<<<<<
impl Display for CellError {
    fn fmt(&self, f: &mut Formatter) -> Result {
        write!(f, "{}: {}", self.cell, self.failure)
    }
}

pub fn show_entries(entries: &[Entry]) {
    for entry in entries {
        println!("{} = {}", entry.cell, entry.value);
    }
}
=======
// Show all cells and how many of them failed, if any did. Return that number.
pub fn show_entries(entries: &[Entry]) -> usize {
    let mut failed = 0;
    for entry in entries {
        match entry.value {
            Ok(n) => println!("{} = {n}", entry.cell),
            Err(failure) => {
                println!("{} = {failure}", entry.cell);
                failed += 1;
            }
        }
    }
    if failed > 0 {
        println!("errors: {failed}");
    }
    failed
}
>>>>>>>
""",
    "cpp": r"""
=== eval.cpp
<<<<<<<
    enum Kind { New, Started, Done } kind = New;
    std::int64_t value = 0;
=======
    enum Kind { New, Done } kind = New;
    std::expected<std::int64_t, Failure> value = 0;
>>>>>>>
<<<<<<<
            return std::unexpected(Failure::DivisionByZero);
=======
            return std::unexpected(Failure{Failure::DivisionByZero});
>>>>>>>
<<<<<<<
        return std::unexpected(Failure::ResultTooBig);
    }
    return a;
=======
        return std::unexpected(Failure{Failure::ResultTooBig});
    }
    return a;
}

// The failure of a formula that uses a failed cell. It blames that cell or the one blamed there.
static Failure use_failed(Cell cell, Failure failure) {
    return failure.kind == Failure::UsesFailed ? failure : Failure{Failure::UsesFailed, cell};
>>>>>>>
<<<<<<<
            operands.push_back(found.value);
            break;
        case Progress::Started:
            return std::unexpected(Failure::DependsOnItself);
=======
            if (!found.value) {
                return std::unexpected(use_failed(cell, found.value.error()));
            }
            operands.push_back(*found.value);
            break;
>>>>>>>
<<<<<<<
    std::expected<void, CellError> work_out(const Sheet &sheet, Frame first) {
=======
    void work_out(const Sheet &sheet, Frame first) {
>>>>>>>
<<<<<<<
            current = {Progress::Started};
            auto needed = run(sheet, frame);
            if (!needed) {
                return std::unexpected(CellError{frame.cell, needed.error()});
            }
            if (*needed) {
=======
            auto needed = run(sheet, frame);
            if (!needed) {
                // The formulas that wait for this cell fail too, so nobody needs the operands.
                operands.clear();
                current = {Progress::Done, std::unexpected(needed.error())};
            } else if (*needed) {
>>>>>>>
<<<<<<<
        return {};
=======
>>>>>>>
<<<<<<<
std::expected<std::vector<Entry>, CellError> evaluate(const Sheet &sheet) {
    Machine machine{std::vector<Progress>(sheet.formulas.size()), {}};
=======
// Check whether the formula of a cell leads back to the cell, directly or through other cells.
static bool is_on_cycle(const Sheet &sheet, Cell cell) {
    std::vector<bool> seen(sheet.formulas.size());
    std::vector<Cell> waiting{cell};
    while (!waiting.empty()) {
        auto formula = sheet.find(waiting.back());
        waiting.pop_back();
        if (!formula) {
            continue;
        }
        for (std::size_t i = formula->start; i < formula->end; ++i) {
            const Step &step = sheet.steps[i];
            if (step.kind != Step::Load) {
                continue;
            }
            if (step.cell == cell) {
                return true;
            }
            if (!seen[position(step.cell)]) {
                seen[position(step.cell)] = true;
                waiting.push_back(step.cell);
            }
        }
    }
    return false;
}

std::vector<Entry> evaluate(const Sheet &sheet) {
    Machine machine{std::vector<Progress>(sheet.formulas.size()), {}};
    for (std::size_t i = 0; i < sheet.formulas.size(); ++i) {
        if (is_on_cycle(sheet, cell_at(i))) {
            machine.progress[i] = {Progress::Done,
                                   std::unexpected(Failure{Failure::DependsOnItself})};
        }
    }
>>>>>>>
<<<<<<<
            auto done = machine.work_out(sheet, {cell, formula->start, formula->end});
            if (!done) {
                return std::unexpected(done.error());
            }
=======
            machine.work_out(sheet, {cell, formula->start, formula->end});
>>>>>>>
=== eval.hpp
<<<<<<<
#include <expected>
#include <vector>

// Work out every cell that is set, by column and then by row.
std::expected<std::vector<Entry>, CellError> evaluate(const Sheet &sheet);
=======
#include <vector>

// Work out every cell that is set, by column and then by row. Cells on a cycle fail before that.
std::vector<Entry> evaluate(const Sheet &sheet);
>>>>>>>
=== main.cpp
<<<<<<<
    auto entries = evaluate(*sheet);
    if (!entries) {
        std::cout << entries.error() << '\n';
        return 1;
    }
    show_entries(*entries);
    return 0;
=======
    return show_entries(evaluate(*sheet)) > 0 ? 2 : 0;
>>>>>>>
=== model.hpp
<<<<<<<
#include <cstdint>
=======
#include <cstdint>
#include <expected>
>>>>>>>
<<<<<<<
    std::size_t row;
=======
    std::size_t row;

    bool operator==(const Cell &) const = default;
>>>>>>>
<<<<<<<
// Why a formula has no value.
enum class Failure { DependsOnItself, DivisionByZero, ResultTooBig };

struct CellError {
    Cell cell;
    Failure failure;
};

// The value of a cell that is set.
struct Entry {
    Cell cell;
    std::int64_t value;
=======
// Why a cell has no value. If a formula uses a failed cell, the failure holds the cell to blame.
struct Failure {
    enum Kind { DependsOnItself, DivisionByZero, ResultTooBig, UsesFailed } kind;
    Cell cell = {};
};

// A cell that is set, with its value or its failure.
struct Entry {
    Cell cell;
    std::expected<std::int64_t, Failure> value;
>>>>>>>
=== show.cpp
<<<<<<<
static std::ostream &operator<<(std::ostream &out, Failure failure) {
    switch (failure) {
    case Failure::DependsOnItself:
        return out << "depends on itself";
    case Failure::DivisionByZero:
        return out << "division by zero";
    case Failure::ResultTooBig:
        return out << "number too big";
=======
static std::ostream &operator<<(std::ostream &out, const Failure &failure) {
    switch (failure.kind) {
    case Failure::DependsOnItself:
        return out << "#cycle";
    case Failure::DivisionByZero:
        return out << "#div";
    case Failure::ResultTooBig:
        return out << "#big";
    case Failure::UsesFailed:
        return out << "#ref " << failure.cell;
>>>>>>>
<<<<<<<
std::ostream &operator<<(std::ostream &out, const CellError &error) {
    return out << error.cell << ": " << error.failure;
}

void show_entries(std::span<const Entry> entries) {
    for (const Entry &entry : entries) {
        std::cout << entry.cell << " = " << entry.value << '\n';
    }
}
=======
std::size_t show_entries(std::span<const Entry> entries) {
    std::size_t failed = 0;
    for (const Entry &entry : entries) {
        std::cout << entry.cell << " = ";
        if (entry.value) {
            std::cout << *entry.value << '\n';
        } else {
            std::cout << entry.value.error() << '\n';
            ++failed;
        }
    }
    if (failed > 0) {
        std::cout << "errors: " << failed << '\n';
    }
    return failed;
}
>>>>>>>
=== show.hpp
<<<<<<<
std::ostream &operator<<(std::ostream &out, const CellError &error);

void show_entries(std::span<const Entry> entries);
=======

// Show all cells and how many of them failed, if any did. Return that number.
std::size_t show_entries(std::span<const Entry> entries);
>>>>>>>
""",
    "go": r"""
=== eval.go
<<<<<<<
	Started
=======
>>>>>>>
<<<<<<<
	kind  ProgressKind
	value int64
=======
	kind    ProgressKind
	value   int64
	failure error
>>>>>>>
<<<<<<<
	return n, nil
}

=======
	return n, nil
}

// The failure of a formula that uses a failed cell. It blames that cell or the one blamed there.
func useFailed(cell Cell, failure error) error {
	if _, ok := failure.(UsesFailed); ok {
		return failure
	}
	return UsesFailed{cell}
}

>>>>>>>
<<<<<<<
		m.operands = append(m.operands, found.value)
	case Started:
		return nil, DependsOnItself
=======
		if found.failure != nil {
			return nil, useFailed(cell, found.failure)
		}
		m.operands = append(m.operands, found.value)
>>>>>>>
<<<<<<<
func (m *Machine) workOut(sheet *Sheet, first *Frame) error {
=======
func (m *Machine) workOut(sheet *Sheet, first *Frame) {
>>>>>>>
<<<<<<<
		current.kind = Started
		needed, err := m.run(sheet, frame)
		if err != nil {
			return CellError{frame.cell, err}
		}
		if needed != nil {
			frames = append(frames, needed)
		} else {
			frames = frames[:len(frames)-1]
			*current = Progress{Done, m.pop()}
		}
	}
	return nil
}

// Work out every cell that is set, by column and then by row.
func evaluate(sheet *Sheet) ([]Entry, error) {
	var m Machine
=======
		needed, err := m.run(sheet, frame)
		if needed != nil {
			frames = append(frames, needed)
			continue
		}
		frames = frames[:len(frames)-1]
		if err != nil {
			// The formulas that wait for this cell fail too, so nobody needs the operands.
			m.operands = nil
			*current = Progress{kind: Done, failure: err}
		} else {
			*current = Progress{kind: Done, value: m.pop()}
		}
	}
}

// Check whether the formula of a cell leads back to the cell, directly or through other cells.
func isOnCycle(sheet *Sheet, cell Cell) bool {
	var seen [columns * rows]bool
	waiting := []Cell{cell}
	for len(waiting) > 0 {
		formula := sheet.find(waiting[len(waiting)-1])
		waiting = waiting[:len(waiting)-1]
		if formula == nil {
			continue
		}
		for _, step := range sheet.steps[formula.start:formula.end] {
			if step.kind != Load {
				continue
			}
			if step.cell == cell {
				return true
			}
			if !seen[position(step.cell)] {
				seen[position(step.cell)] = true
				waiting = append(waiting, step.cell)
			}
		}
	}
	return false
}

// Work out every cell that is set, by column and then by row. Cells on a cycle fail before that.
func evaluate(sheet *Sheet) []Entry {
	var m Machine
	for i := range m.progress {
		if isOnCycle(sheet, cellAt(i)) {
			m.progress[i] = Progress{kind: Done, failure: DependsOnItself}
		}
	}
>>>>>>>
<<<<<<<
			if err := m.workOut(sheet, &Frame{cell, formula.start, formula.end}); err != nil {
				return nil, err
			}
		}
		if found.kind == Done {
			entries = append(entries, Entry{cell, found.value})
		}
	}
	return entries, nil
=======
			m.workOut(sheet, &Frame{cell, formula.start, formula.end})
		}
		if found.kind == Done {
			entries = append(entries, Entry{cell, found.value, found.failure})
		}
	}
	return entries
>>>>>>>
=== main.go
<<<<<<<
	entries, err := evaluate(sheet)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	showEntries(entries)
=======
	if showEntries(evaluate(sheet)) > 0 {
		os.Exit(2)
	}
>>>>>>>
=== model.go
<<<<<<<
// Why a formula has no value.
=======
// Why a cell has no value.
>>>>>>>
<<<<<<<
type CellError struct {
	cell    Cell
	failure error
}

// The value of a cell that is set.
type Entry struct {
	cell  Cell
	value int64
}
=======
// Why a formula that uses a failed cell has no value. It holds the cell to blame.
type UsesFailed struct{ cell Cell }

// A cell that is set, with its value or its failure.
type Entry struct {
	cell    Cell
	value   int64
	failure error
}
>>>>>>>
=== show.go
<<<<<<<
		return "depends on itself"
	case DivisionByZero:
		return "division by zero"
	default:
		return "number too big"
=======
		return "#cycle"
	case DivisionByZero:
		return "#div"
	default:
		return "#big"
>>>>>>>
<<<<<<<
func (err CellError) Error() string {
	return fmt.Sprintf("%v: %v", err.cell, err.failure)
}

func showEntries(entries []Entry) {
	for _, entry := range entries {
		fmt.Printf("%v = %d\n", entry.cell, entry.value)
	}
=======
func (failure UsesFailed) Error() string {
	return fmt.Sprint("#ref ", failure.cell)
}

// Show all cells and how many of them failed, if any did. Return that number.
func showEntries(entries []Entry) int {
	failed := 0
	for _, entry := range entries {
		if entry.failure != nil {
			fmt.Printf("%v = %v\n", entry.cell, entry.failure)
			failed++
		} else {
			fmt.Printf("%v = %d\n", entry.cell, entry.value)
		}
	}
	if failed > 0 {
		fmt.Printf("errors: %d\n", failed)
	}
	return failed
>>>>>>>
""",
}

CASES = {
    "the other cells keep their values": b"A1 = 6 / 2\nA2 = 5 / 0\nB1 = A1 * 2\nB2 = 9223372036854775807 + B1\nC1 = B1 - 10\n",
    "a failure reaches other cells": b"C1 = B1 * 2\nB1 = A1 + 1\nA1 = 1 / 0\nD1 = 4\n",
    "a cell that refers to itself": b"A1 = 2 * A1\nB1 = 3\n",
    "a cycle and the cells around it": b"A1 = B1 + 1\nB1 = C1 * 2\nC1 = E1 + D1\nD1 = B1\nE1 = 5\nF1 = A1 - E1\n",
    "no failure": b"A1 = 2\nB1 = A1 / 1 - C1\n",
    "the first failed cell counts": b"A1 = C1 + B1\nB1 = 1 / 0\nC1 = 9223372036854775807 + 1\nD1 = 1 + B1 * C1\n",
    "a failed cell or an own failure first": b"A1 = 1 / 0 + D1\nA2 = D1 + 1 / 0\nA3 = D1 / 0\nA4 = 0 * D1\nD1 = 5 / 0\n",
    "an operator runs as soon as it can": b"A1 = 9223372036854775807 + 1 * D1\nA2 = 9223372036854775807 + 1 + D1\nD1 = 7 / 0\n",
    "a cycle behind a failure": b"A1 = 1 / 0 + A1\nB1 = 2 / 0 - C1\nC1 = B1\nD1 = C1\n",
    "a cycle behind a failed cell": b"A1 = B1 + C1\nB1 = 1 / 0\nC1 = A1 * 2\nD1 = B1 + C1\n",
    "two cycles share a cell": b"A1 = B1 + C1\nB1 = A1\nC1 = A1\n",
    "another way into a cycle": b"A1 = B1 + D1\nB1 = C1\nC1 = A1\nD1 = B1\nE1 = D1\nA2 = D2 + B2\nB2 = C2\nC2 = A2\nD2 = B2\n",
    "between two cycles": b"A1 = B1\nB1 = A1\nC1 = D1 + B1\nD1 = 1 + E1\nE1 = E1\nB2 = C1 + A1\n",
    "a cycle that comes later": b"A1 = 1 + B1\nB1 = C1\nC1 = D1\nD1 = 2 + B1\n",
    "operands of a failed formula": b"A1 = 1 + 2 * (3 - B1)\nB1 = 4 * (5 + 1 / 0)\nC1 = 7 - D1\nD1 = 2 * (1 + E1)\nE1 = 3\n",
    "a sign in front": b"A1 = 0 - 9223372036854775807 - 1\nA2 = -A1\nA3 = -A2\nA4 = -(1 - A3)\nA5 = A1 / -1\nA6 = +A1\n",
    "cells that aren't set": b"A1 = 5 / B1\nA2 = 5 - B1\nA3 = B1 + A1\n",
    "a long way to the failure": "".join(f"A{row} = A{row + 1} + 1\n" for row in range(1, 30)).encode() + b"A30 = B1 - A31\nB1 = 0 / 0\n",
    "output in order": b"H99 = 1 / 0\nB10 = A1\nB9 = H99\nA1 = B9\nA10 = 3\nA9 = A10\n",
    "a mistake in the text after failures": b"A1 = 1 / 0\nB1 = B1\nC1 = 2 $\n",
    "a cell that is set again after failures": b"A1 = A1\nB1 = A1\nA1 = 1\n",
    "no cells": b"\n   \n",
}


def mentions(item):
    """Return all cells in a part of a formula from the old parser."""
    if isinstance(item, str):
        return {item}
    if isinstance(item, int):
        return set()
    return set().union(*(mentions(part) for _, part in ([item] if isinstance(item, tuple) else item)))


def reach(name, uses):
    """Return every cell that this one uses, directly or not."""
    found, new = set(), uses[name]
    while new:
        found |= new
        new = set().union(*(uses[cell] for cell in new)) - found
    return found


def work_out(sheet):
    """Return the value or the error of every cell that is set."""
    uses = {name: mentions(formula) & sheet.keys() for name, formula in sheet.items()}
    values = {name: "#cycle" for name in sheet if name in reach(name, uses)}

    def look_up(name):
        if name not in sheet:
            return 0
        if name not in values:
            try:
                values[name] = run(sheet[name])
            except Stop as failure:
                values[name] = str(failure)
        return values[name]

    def fits(n):
        if not SMALLEST <= n <= LARGEST:
            raise Stop("#big")
        return n

    def run(item):
        if isinstance(item, int):
            return item
        if isinstance(item, str):
            value = look_up(item)
            if isinstance(value, str):
                raise Stop(value if value.startswith("#ref") else f"#ref {item}")
            return value
        if isinstance(item, tuple):
            sign, value = item
            return fits(-run(value)) if sign == "-" else run(value)
        total = run(item[0][1])
        for operator, part in item[1:]:
            n = run(part)
            if operator == "/":
                if n == 0:
                    raise Stop("#div")
                total = fits(abs(total) // abs(n) * (1 if (total < 0) == (n < 0) else -1))
            else:
                total = fits(total + n if operator == "+" else total - n if operator == "-" else total * n)
        return total

    return {name: look_up(name) for name in sorted(sheet, key=lambda name: (name[0], int(name[1:])))}


def model(data):
    sheet = {}
    try:
        for line in data.split(b"\n"):
            parse(line, sheet)
    except Stop:
        return stop_at_first(data)
    values = work_out(sheet)
    errors = sum(isinstance(value, str) for value in values.values())
    return "".join(f"{name} = {value}\n" for name, value in values.items()) + (f"errors: {errors}\n" if errors else ""), 2 if errors else 0


def random_case(rng):
    if rng.random() < 0.15:
        return random_old_case(rng)
    # In a tangled sheet a cell can use any other. Otherwise it only uses cells further along.
    tangled, lines = rng.random() < 0.5, []
    names = rng.sample(["A1", "A2", "A10", "B1", "B7", "C12", "D3", "H99"], rng.randrange(2, 6 if tangled else 8))
    for i, name in enumerate(names):
        parts = []
        for _ in range(rng.choice([1, 2, 2, 2, 3])):
            kind = rng.random()
            if kind < 0.7:
                part = rng.choice(names if tangled else [*names[i + 1:], "E5", "2"])
            elif kind < 0.77:
                part = rng.choice(["1 / 0", "(3 - 3 / 0)", "9223372036854775807", "(9223372036854775807 + 1)", "0"])
            else:
                part = str(rng.randrange(1, 20))
            parts += [rng.choice(["", "", "", "-"]) + part, rng.choice([" + ", " - ", "*", " / "])]
        lines.append(f"{name} = {''.join(parts[:-1])}")
    rng.shuffle(lines)
    if rng.random() < 0.08:
        lines.insert(rng.randrange(len(lines) + 1), rng.choice(["", f"F1 = 2 {rng.choice(WRONG)}", f"{names[0]} = 1"]))
    return "\n".join(lines).encode() + b"\n"
