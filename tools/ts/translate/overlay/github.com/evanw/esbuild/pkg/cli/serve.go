package cli

import "github.com/evanw/esbuild/internal/logger"

func serveImpl(osArgs []string) {
	logger.PrintErrorToStderr(osArgs, "this build has no server")
}
