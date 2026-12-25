package module

import "github.com/microsoft/TypeScript/tsc/internal/packagejson"

// Packages is what this resolver knows about package.json files.
func (c *ResolutionData) Packages() *packagejson.InfoCache { return c.packageJsonInfoCache }
