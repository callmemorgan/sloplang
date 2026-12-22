package main

import (
	"os"

	"github.com/microsoft/TypeScript/tsc/internal/tspath"
)

func (disk) ReadFile(path tspath.RootedFilePath) (string, bool) {
	s, ok := os.ReadText(string(path))
	if len(s) >= 3 && s[:3] == "\ufeff" {
		s = s[3:]
	}
	return s, ok
}
