package main

import "math"

// One line of the text without its newline.
type Line struct {
	text   []byte
	number int
}

// A token and its place in the line. The end is the byte after it.
type Lexeme struct {
	token      Token
	start, end int
}

// Describe a mistake in the token that starts here.
func mistakeAt(line Line, start int, mistake Mistake) TextError {
	return TextError{line.number, start + 1, mistake}
}

func isDigit(c byte) bool {
	return c >= '0' && c <= '9'
}

func readNumber(line Line, start int) (Lexeme, error) {
	var n int64
	end := start
	for end < len(line.text) && isDigit(line.text[end]) {
		digit := int64(line.text[end] - '0')
		if n > (math.MaxInt64-digit)/10 {
			return Lexeme{}, mistakeAt(line, start, Mistake{kind: NumberTooBig})
		}
		n = n*10 + digit
		end++
	}
	return Lexeme{Token{kind: Number, number: n}, start, end}, nil
}

// Read a capital letter and all digits after it. A row can't start with a zero.
func readCell(line Line, start int) (Lexeme, error) {
	column := line.text[start]
	row := 0
	end := start + 1
	for end < len(line.text) && isDigit(line.text[end]) {
		row = row*10 + int(line.text[end]-'0')
		if row == 0 || row > rows {
			return Lexeme{}, mistakeAt(line, start, Mistake{kind: NoSuchCell})
		}
		end++
	}
	if row == 0 || column >= 'A'+columns {
		return Lexeme{}, mistakeAt(line, start, Mistake{kind: NoSuchCell})
	}
	return Lexeme{Token{kind: Name, cell: Cell{column, row}}, start, end}, nil
}

func symbol(c byte) (TokenKind, bool) {
	switch c {
	case '+':
		return Plus, true
	case '-':
		return Minus, true
	case '*':
		return Star, true
	case '/':
		return Slash, true
	case '(':
		return Open, true
	case ')':
		return Close, true
	case '=':
		return Equals, true
	}
	return 0, false
}

// Skip spaces and read one token.
func nextToken(line Line, from int) (Lexeme, error) {
	start := from
	for start < len(line.text) && line.text[start] == ' ' {
		start++
	}
	if start == len(line.text) {
		return Lexeme{Token{kind: End}, start, start}, nil
	}
	c := line.text[start]
	if isDigit(c) {
		return readNumber(line, start)
	}
	if c >= 'A' && c <= 'Z' {
		return readCell(line, start)
	}
	kind, ok := symbol(c)
	if !ok {
		return Lexeme{}, mistakeAt(line, start, Mistake{kind: UnknownCharacter})
	}
	return Lexeme{Token{kind: kind}, start, start + 1}, nil
}
