package main

import "bytes"

// How many parentheses can be open at once.
const maxDepth = 50

// A line and the token in it that comes next.
type Reader struct {
	line Line
	next Lexeme
}

func (r *Reader) advance() (err error) {
	r.next, err = nextToken(r.line, r.next.end)
	return err
}

// Describe a mistake in the next token.
func (r *Reader) wrong(mistake Mistake) TextError {
	return mistakeAt(r.line, r.next.start, mistake)
}

// Read a number, a cell or a sum in parentheses.
func (r *Reader) value(sheet *Sheet, depth int) error {
	token := r.next.token
	switch token.kind {
	case Number:
		sheet.steps = append(sheet.steps, Step{kind: Push, number: token.number})
	case Name:
		sheet.steps = append(sheet.steps, Step{kind: Load, cell: token.cell})
	case Open:
		if depth == maxDepth {
			return r.wrong(Mistake{kind: TooDeep})
		}
		if err := r.advance(); err != nil {
			return err
		}
		if err := r.sum(sheet, depth+1); err != nil {
			return err
		}
		if r.next.token.kind != Close {
			return r.wrong(Mistake{ExpectedClose, r.next.token})
		}
	default:
		return r.wrong(Mistake{ExpectedValue, token})
	}
	return r.advance()
}

// Read a value with an optional sign. A minus sign subtracts the value from zero.
func (r *Reader) factor(sheet *Sheet, depth int) error {
	sign := r.next.token.kind
	if sign == Minus {
		sheet.steps = append(sheet.steps, Step{kind: Push, number: 0})
	}
	if sign == Plus || sign == Minus {
		if err := r.advance(); err != nil {
			return err
		}
	}
	if err := r.value(sheet, depth); err != nil {
		return err
	}
	if sign == Minus {
		sheet.steps = append(sheet.steps, Step{kind: Apply, op: Subtract})
	}
	return nil
}

// Read factors joined by * and /.
func (r *Reader) product(sheet *Sheet, depth int) error {
	if err := r.factor(sheet, depth); err != nil {
		return err
	}
	for r.next.token.kind == Star || r.next.token.kind == Slash {
		op := Multiply
		if r.next.token.kind == Slash {
			op = Divide
		}
		if err := r.advance(); err != nil {
			return err
		}
		if err := r.factor(sheet, depth); err != nil {
			return err
		}
		sheet.steps = append(sheet.steps, Step{kind: Apply, op: op})
	}
	return nil
}

// Read products joined by + and -.
func (r *Reader) sum(sheet *Sheet, depth int) error {
	if err := r.product(sheet, depth); err != nil {
		return err
	}
	for r.next.token.kind == Plus || r.next.token.kind == Minus {
		op := Add
		if r.next.token.kind == Minus {
			op = Subtract
		}
		if err := r.advance(); err != nil {
			return err
		}
		if err := r.product(sheet, depth); err != nil {
			return err
		}
		sheet.steps = append(sheet.steps, Step{kind: Apply, op: op})
	}
	return nil
}

// Read what follows the name of a cell and set the cell.
func (r *Reader) define(sheet *Sheet, cell Cell) error {
	if sheet.find(cell) != nil {
		return r.wrong(Mistake{kind: AlreadySet})
	}
	if err := r.advance(); err != nil {
		return err
	}
	if r.next.token.kind != Equals {
		return r.wrong(Mistake{ExpectedEquals, r.next.token})
	}
	if err := r.advance(); err != nil {
		return err
	}
	start := len(sheet.steps)
	if err := r.sum(sheet, 0); err != nil {
		return err
	}
	if r.next.token.kind != End {
		return r.wrong(Mistake{ExpectedOperator, r.next.token})
	}
	sheet.set(cell, Formula{start, len(sheet.steps)})
	return nil
}

// Read one line. A blank line changes nothing.
func parseLine(line Line, sheet *Sheet) error {
	next, err := nextToken(line, 0)
	if err != nil {
		return err
	}
	r := Reader{line, next}
	switch next.token.kind {
	case Name:
		return r.define(sheet, next.token.cell)
	case End:
		return nil
	default:
		return r.wrong(Mistake{ExpectedCell, next.token})
	}
}

// Read the whole text and stop at the first mistake.
func parse(src []byte) (*Sheet, error) {
	sheet := &Sheet{}
	for i, text := range bytes.Split(src, []byte("\n")) {
		if err := parseLine(Line{text, i + 1}, sheet); err != nil {
			return nil, err
		}
	}
	return sheet, nil
}
