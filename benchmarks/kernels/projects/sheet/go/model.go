package main

// The sheet has the columns A to H and the rows 1 to 99.
const (
	columns = 8
	rows    = 99
)

// The column is a capital letter. Rows count from 1.
type Cell struct {
	column byte
	row    int
}

type TokenKind int

const (
	Number TokenKind = iota
	Name
	Plus
	Minus
	Star
	Slash
	Open
	Close
	Equals
	End
)

type Token struct {
	kind   TokenKind
	number int64
	cell   Cell
}

type Operator int

const (
	Add Operator = iota
	Subtract
	Multiply
	Divide
)

type StepKind int

const (
	Push StepKind = iota
	Load
	Apply
)

// One step of a formula in postfix order. An operator replaces the two operands before it.
type Step struct {
	kind   StepKind
	number int64
	cell   Cell
	op     Operator
}

// The place of one formula in the list of steps that all formulas share.
type Formula struct{ start, end int }

type MistakeKind int

const (
	UnknownCharacter MistakeKind = iota
	NoSuchCell
	NumberTooBig
	AlreadySet
	TooDeep
	ExpectedCell
	ExpectedEquals
	ExpectedValue
	ExpectedOperator
	ExpectedClose
)

// What is wrong with the text. If a token doesn't fit, the mistake holds that token.
type Mistake struct {
	kind  MistakeKind
	token Token
}

// Lines and columns count from 1.
type TextError struct {
	line, column int
	mistake      Mistake
}

// Why a formula has no value.
type Failure int

const (
	DependsOnItself Failure = iota
	DivisionByZero
	ResultTooBig
)

type CellError struct {
	cell    Cell
	failure error
}

// The value of a cell that is set.
type Entry struct {
	cell  Cell
	value int64
}
