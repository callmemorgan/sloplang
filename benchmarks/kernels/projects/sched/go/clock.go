package main

import (
	"fmt"
	"strings"
)

// Read a text that is all digits. The caller limits its length.
func digits(text string) (int, bool) {
	n := 0
	for _, c := range text {
		if c < '0' || c > '9' {
			return 0, false
		}
		n = n*10 + int(c-'0')
	}
	return n, true
}

// Read a number with one or two digits and no leading zero.
func number(text string) (int, bool) {
	if len(text) == 0 || len(text) > 2 || len(text) == 2 && text[0] == '0' {
		return 0, false
	}
	return digits(text)
}

// Read the two digits of a minute, 00 to 59.
func minute(text string) (int, bool) {
	if len(text) != 2 {
		return 0, false
	}
	n, ok := digits(text)
	return n, ok && n < 60
}

// Read a time on day 1, such as 9:05.
func readTime(text string) (int, bool) {
	before, after, found := strings.Cut(text, ":")
	if !found {
		return 0, false
	}
	hours, ok := number(before)
	if !ok || hours >= 24 {
		return 0, false
	}
	rest, ok := minute(after)
	return hours*60 + rest, ok
}

// Read a duration, such as 45m, 2h or 1h05m.
func readDuration(text string) (int, bool) {
	before, after, found := strings.Cut(text, "h")
	if !found {
		before, found = strings.CutSuffix(text, "m")
		n, ok := number(before)
		return n, found && ok && n > 0 && n < 60
	}
	hours, ok := number(before)
	if !ok || hours == 0 {
		return 0, false
	}
	if after == "" {
		return hours * 60, true
	}
	after, found = strings.CutSuffix(after, "m")
	rest, ok := minute(after)
	return hours*60 + rest, found && ok
}

// Show a time, such as 9:05 or day 2 0:30.
func showTime(minutes int) string {
	time := fmt.Sprintf("%d:%02d", minutes/60%24, minutes%60)
	if minutes < 1440 {
		return time
	}
	return fmt.Sprintf("day %d %s", minutes/1440+1, time)
}

// Show a duration in its shortest form, such as 45m, 2h or 1h05m.
func showDuration(minutes int) string {
	hours, rest := minutes/60, minutes%60
	if hours == 0 {
		return fmt.Sprintf("%dm", rest)
	}
	if rest == 0 {
		return fmt.Sprintf("%dh", hours)
	}
	return fmt.Sprintf("%dh%02dm", hours, rest)
}
