package main

import "fmt"

func (cell Cell) String() string {
	return fmt.Sprintf("%c%d", cell.column, cell.row)
}

func (token Token) String() string {
	switch token.kind {
	case Number:
		return fmt.Sprint(token.number)
	case Name:
		return token.cell.String()
	case Plus:
		return "+"
	case Minus:
		return "-"
	case Star:
		return "*"
	case Slash:
		return "/"
	case Open:
		return "("
	case Close:
		return ")"
	case Equals:
		return "="
	default:
		return "the end"
	}
}

func (mistake Mistake) String() string {
	switch mistake.kind {
	case UnknownCharacter:
		return "unknown character"
	case NoSuchCell:
		return "no such cell"
	case NumberTooBig:
		return "number too big"
	case AlreadySet:
		return "cell already set"
	case TooDeep:
		return "nesting too deep"
	case ExpectedCell:
		return fmt.Sprint("expected a cell but found ", mistake.token)
	case ExpectedEquals:
		return fmt.Sprint("expected = but found ", mistake.token)
	case ExpectedValue:
		return fmt.Sprint("expected a value but found ", mistake.token)
	case ExpectedOperator:
		return fmt.Sprint("expected an operator but found ", mistake.token)
	default:
		return fmt.Sprint("expected ) but found ", mistake.token)
	}
}

func (err TextError) Error() string {
	return fmt.Sprintf("line %d: %v at column %d", err.line, err.mistake, err.column)
}

func (failure Failure) Error() string {
	switch failure {
	case DependsOnItself:
		return "depends on itself"
	case DivisionByZero:
		return "division by zero"
	default:
		return "number too big"
	}
}

func (err CellError) Error() string {
	return fmt.Sprintf("%v: %v", err.cell, err.failure)
}

func showEntries(entries []Entry) {
	for _, entry := range entries {
		fmt.Printf("%v = %d\n", entry.cell, entry.value)
	}
}
