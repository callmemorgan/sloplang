// Command bundle is esbuild's command line. The translated build has no server
// or watch mode.
package main

import (
	"os"

	"github.com/evanw/esbuild/pkg/cli"
)

func main() { os.Exit(cli.Run(os.Args[1:])) }
