package main

import "strings"

// A name has 1 to 12 lowercase letters.
func readName(field string) (string, error) {
	if len(field) == 0 || len(field) > 12 {
		return "", Reason{kind: BadName}
	}
	for _, c := range []byte(field) {
		if c < 'a' || c > 'z' {
			return "", Reason{kind: BadName}
		}
	}
	return field, nil
}

// An amount is at least one cent.
func readAmount(field string) (uint64, error) {
	cents, ok := readHundredths(field)
	if !ok || cents == 0 {
		return 0, Reason{kind: BadAmount}
	}
	return cents, nil
}

// A percentage is at most 100.00.
func readPercentage(field string) (uint64, error) {
	rate, ok := readHundredths(field)
	if !ok || rate > 10000 {
		return 0, Reason{kind: BadPercentage}
	}
	return rate, nil
}

// Read the fields after open or close.
func readAccount(fields []string) (string, error) {
	if len(fields) != 2 {
		return "", Reason{kind: WrongFieldCount}
	}
	return readName(fields[1])
}

// Read the fields after deposit or withdraw.
func readPosting(fields []string) (Posting, error) {
	if len(fields) != 3 {
		return Posting{}, Reason{kind: WrongFieldCount}
	}
	name, err := readName(fields[1])
	if err != nil {
		return Posting{}, err
	}
	cents, err := readAmount(fields[2])
	if err != nil {
		return Posting{}, err
	}
	return Posting{name, cents}, nil
}

// Read the fields after transfer.
func readMovement(fields []string) (Movement, error) {
	if len(fields) != 4 {
		return Movement{}, Reason{kind: WrongFieldCount}
	}
	from, err := readName(fields[1])
	if err != nil {
		return Movement{}, err
	}
	to, err := readName(fields[2])
	if err != nil {
		return Movement{}, err
	}
	cents, err := readAmount(fields[3])
	if err != nil {
		return Movement{}, err
	}
	return Movement{from, to, cents}, nil
}

// Read the field after interest.
func readRate(fields []string) (uint64, error) {
	if len(fields) != 2 {
		return 0, Reason{kind: WrongFieldCount}
	}
	return readPercentage(fields[1])
}

// Read a line that holds an operation.
func readOperation(line string) (Operation, error) {
	fields := strings.Split(line, " ")
	switch fields[0] {
	case "open":
		name, err := readAccount(fields)
		return Open{name}, err
	case "deposit":
		posting, err := readPosting(fields)
		return Deposit{posting}, err
	case "withdraw":
		posting, err := readPosting(fields)
		return Withdraw{posting}, err
	case "transfer":
		movement, err := readMovement(fields)
		return Transfer{movement}, err
	case "interest":
		rate, err := readRate(fields)
		return Interest{rate}, err
	case "close":
		name, err := readAccount(fields)
		return Close{name}, err
	}
	return nil, Reason{kind: UnknownOperation}
}
