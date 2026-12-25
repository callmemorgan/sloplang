package tsoptions

import (
	"github.com/microsoft/TypeScript/tsc/internal/core"
	"github.com/microsoft/TypeScript/tsc/internal/json"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
)

type plugin core.PluginImport

func (p plugin) MarshalJSONTo(e *json.Encoder) error {
	e.WriteToken(json.BeginObject)
	e.Field("name", p.Name)
	return e.WriteToken(json.EndObject)
}

// MarshalJSONTo writes the fields that Go finds with reflection.
func (c *TSConfig) MarshalJSONTo(e *json.Encoder) error {
	for _, name := range []string{"mapRoot", "maxNodeModuleJsDepth", "plugins", "sourceRoot"} {
		v, _ := c.CompilerOptions.Get(name)
		switch v := v.(type) {
		case tspath.SourceMapLocation:
			c.CompilerOptions.Set(name, string(v))
		case *int:
			c.CompilerOptions.Set(name, *v)
		case []core.PluginImport:
			plugins := []any{}
			for _, p := range v {
				plugins = append(plugins, plugin(p))
			}
			c.CompilerOptions.Set(name, plugins)
		}
	}
	e.WriteToken(json.BeginObject)
	e.Field("compilerOptions", c.CompilerOptions)
	if c.References != nil {
		e.Field("references", c.References)
	}
	for _, f := range []struct {
		name  string
		items []string
	}{{"files", c.Files}, {"include", c.Include}, {"exclude", c.Exclude}} {
		if f.items != nil {
			e.Field(f.name, f.items)
		}
	}
	if c.CompileOnSave != nil {
		e.Field("compileOnSave", *c.CompileOnSave)
	}
	return e.WriteToken(json.EndObject)
}
