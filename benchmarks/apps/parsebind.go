// Command parsebind reads, parses and binds each file in a list, as `sts time LIST` does, and prints how much it read.
// Like tools/ts/graph.go, it uses packages that are internal to TypeScript. measure.py builds both inside a checkout.
package main

import (
	"bytes"
	"fmt"
	"os"
	"strings"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/binder"
	"github.com/microsoft/TypeScript/tsc/internal/core"
	"github.com/microsoft/TypeScript/tsc/internal/parser"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
)

func main() {
	list, err := os.ReadFile(os.Args[1])
	if err != nil {
		panic(err)
	}
	total, nodes := 0, 0
	for _, path := range strings.Split(strings.TrimSuffix(string(list), "\n"), "\n") {
		src, err := os.ReadFile(path)
		if err != nil {
			panic(err)
		}
		total += len(src)
		src = bytes.TrimPrefix(src, []byte("\xef\xbb\xbf"))
		name := tspath.RootedFilePathFromAbsolute(path)
		file := parser.ParseSourceFile(ast.SourceFileParseOptions{FileName: name}, string(src), core.GetScriptKindFromFileName(name))
		binder.BindSourceFile(file)
		nodes += file.NodeCount
	}
	fmt.Printf("%d bytes %d nodes\n", total, nodes)
}
