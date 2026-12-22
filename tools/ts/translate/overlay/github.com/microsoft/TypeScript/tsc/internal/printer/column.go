package printer

import "github.com/microsoft/TypeScript/tsc/internal/core"

// The original slices the whole output, which is free in Go.
func (w *textWriter) GetColumn() core.UTF16Offset {
	if w.lineStart {
		return core.UTF16Offset(w.indent * w.indentSize)
	}
	return core.UTF16Len(w.builder.Tail(int(w.linePos)))
}
