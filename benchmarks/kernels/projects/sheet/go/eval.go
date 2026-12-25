package main

import "math"

type ProgressKind int

const (
	New ProgressKind = iota
	Started
	Done
)

// How far the work on a cell is. A cell that isn't set stays new.
type Progress struct {
	kind  ProgressKind
	value int64
}

// A formula at work. The steps before next are done.
type Frame struct {
	cell      Cell
	next, end int
}

// Combine two operands. Division rounds toward zero.
func calculate(op Operator, a, b int64) (int64, error) {
	var n int64
	var fits bool
	switch op {
	case Add:
		n = a + b
		fits = (n > a) == (b > 0)
	case Subtract:
		n = a - b
		fits = (n < a) == (b > 0)
	case Multiply:
		n = a * b
		fits = a == 0 || n/a == b && (a != -1 || b != math.MinInt64)
	case Divide:
		if b == 0 {
			return 0, DivisionByZero
		}
		n = a / b
		fits = a != math.MinInt64 || b != -1
	}
	if !fits {
		return 0, ResultTooBig
	}
	return n, nil
}

// The progress of all cells by position, and the operands of the formulas at work.
type Machine struct {
	progress [columns * rows]Progress
	operands []int64
}

func (m *Machine) pop() int64 {
	last := len(m.operands) - 1
	n := m.operands[last]
	m.operands = m.operands[:last]
	return n
}

// Load the value of a cell, or 0 if it isn't set. Return its frame if it isn't known yet.
func (m *Machine) load(sheet *Sheet, cell Cell) (*Frame, error) {
	switch found := m.progress[position(cell)]; found.kind {
	case Done:
		m.operands = append(m.operands, found.value)
	case Started:
		return nil, DependsOnItself
	case New:
		if formula := sheet.find(cell); formula != nil {
			return &Frame{cell, formula.start, formula.end}, nil
		}
		m.operands = append(m.operands, 0)
	}
	return nil, nil
}

// Run a formula until it ends or needs a cell that isn't known yet. Return that cell's frame.
func (m *Machine) run(sheet *Sheet, frame *Frame) (*Frame, error) {
	for frame.next < frame.end {
		switch step := sheet.steps[frame.next]; step.kind {
		case Push:
			m.operands = append(m.operands, step.number)
		case Load:
			needed, err := m.load(sheet, step.cell)
			if needed != nil || err != nil {
				return needed, err
			}
		case Apply:
			b := m.pop()
			a := m.pop()
			n, err := calculate(step.op, a, b)
			if err != nil {
				return nil, err
			}
			m.operands = append(m.operands, n)
		}
		frame.next++
	}
	return nil, nil
}

// Work out a cell and all that it needs. A list holds the frames, as chains can be very long.
func (m *Machine) workOut(sheet *Sheet, first *Frame) error {
	frames := []*Frame{first}
	for len(frames) > 0 {
		frame := frames[len(frames)-1]
		current := &m.progress[position(frame.cell)]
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
	var entries []Entry
	for i, formula := range sheet.formulas {
		cell := cellAt(i)
		found := &m.progress[i]
		if formula != nil && found.kind == New {
			if err := m.workOut(sheet, &Frame{cell, formula.start, formula.end}); err != nil {
				return nil, err
			}
		}
		if found.kind == Done {
			entries = append(entries, Entry{cell, found.value})
		}
	}
	return entries, nil
}
