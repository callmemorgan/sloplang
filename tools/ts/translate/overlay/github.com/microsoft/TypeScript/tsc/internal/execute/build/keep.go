package build

import (
	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
)

// KeepsSourceFiles says whether an earlier project left files for this one.
func (h *compilerHost) KeepsSourceFiles() bool {
	for range h.host.sourceFiles.entries.Range {
		return true
	}
	return false
}

// KeepSourceFile adds a file that a copy of the program loaded, as if
// GetSourceFile had read it here.
func (h *compilerHost) KeepSourceFile(file *ast.SourceFile) {
	name := file.FileName()
	if name.IsDeclarationFile() || name.ExtensionIs(tspath.ExtensionJson) {
		h.host.sourceFiles.loadOrStore(file.ParseOptions(), func(ast.SourceFileParseOptions) *ast.SourceFile { return file }, false)
	}
}
