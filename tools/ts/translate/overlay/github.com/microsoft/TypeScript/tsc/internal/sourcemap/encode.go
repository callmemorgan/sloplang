package sourcemap

import "github.com/microsoft/TypeScript/tsc/internal/json"

func (m *RawSourceMap) MarshalJSONTo(e *json.Encoder) error {
	e.WriteToken(json.BeginObject)
	e.Field("version", m.Version)
	e.Field("file", m.File)
	if m.SourceRoot != "" {
		e.Field("sourceRoot", m.SourceRoot)
	}
	e.Field("sources", m.Sources)
	e.Field("names", m.Names)
	e.Field("mappings", m.Mappings)
	if m.SourcesContent != nil {
		e.WriteToken(json.String("sourcesContent"))
		e.WriteToken(json.BeginArray)
		for _, s := range m.SourcesContent {
			if s == nil {
				e.WriteToken(json.Null)
			} else {
				e.WriteToken(json.String(*s))
			}
		}
		e.WriteToken(json.EndArray)
	}
	return e.WriteToken(json.EndObject)
}
