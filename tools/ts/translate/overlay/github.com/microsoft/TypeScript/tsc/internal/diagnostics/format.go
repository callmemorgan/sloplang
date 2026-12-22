package diagnostics

import (
	"strings"

	"golang.org/x/text/language"
)

// Format fills in {0}, {1} and so on, without a regular expression.
func Format(text string, args []string) string {
	if len(args) == 0 {
		return text
	}
	var b strings.Builder
	start := 0
	for i := 0; i < len(text); i++ {
		if text[i] != '{' {
			continue
		}
		j, n := i+1, 0
		for j < len(text) && text[j] >= '0' && text[j] <= '9' {
			n = min(n*10+int(text[j]-'0'), 1<<20)
			j++
		}
		if j == i+1 || j == len(text) || text[j] != '}' {
			continue
		}
		if n >= len(args) {
			panic("Invalid formatting placeholder")
		}
		b.WriteString(text[start:i])
		b.WriteString(strings.ToValidUTF8(args[n], "\uFFFD"))
		start = j + 1
		i = j
	}
	b.WriteString(text[start:])
	return b.String()
}

// Messages come out in English.
func getLocalizedMessages(loc language.Tag) map[Key]string { return nil }
