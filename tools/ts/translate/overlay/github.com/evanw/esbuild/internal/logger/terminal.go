package logger

import "os"

// GetTerminalInfo never finds a terminal, so messages have no colors.
func GetTerminalInfo(file *os.File) (info TerminalInfo) { return }
