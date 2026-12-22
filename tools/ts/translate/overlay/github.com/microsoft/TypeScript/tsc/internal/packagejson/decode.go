package packagejson

import "github.com/microsoft/TypeScript/tsc/internal/json"

type manifest struct {
	HeaderFields
	PathFields
	DependencyFields
	TypeScript Expected[typeScriptFields]
}

func (m *manifest) UnmarshalJSONFrom(d *json.Decoder) error {
	return d.Fields(func(name string) error {
		switch name {
		case "name":
			return json.UnmarshalDecode(d, &m.Name)
		case "version":
			return json.UnmarshalDecode(d, &m.Version)
		case "type":
			return json.UnmarshalDecode(d, &m.Type)
		case "tsconfig":
			return json.UnmarshalDecode(d, &m.TSConfig)
		case "main":
			return json.UnmarshalDecode(d, &m.Main)
		case "types":
			return json.UnmarshalDecode(d, &m.Types)
		case "typings":
			return json.UnmarshalDecode(d, &m.Typings)
		case "typesVersions":
			return json.UnmarshalDecode(d, &m.TypesVersions)
		case "imports":
			return json.UnmarshalDecode(d, &m.Imports)
		case "exports":
			return json.UnmarshalDecode(d, &m.Exports)
		case "dependencies":
			return json.UnmarshalDecode(d, &m.Dependencies)
		case "devDependencies":
			return json.UnmarshalDecode(d, &m.DevDependencies)
		case "peerDependencies":
			return json.UnmarshalDecode(d, &m.PeerDependencies)
		case "optionalDependencies":
			return json.UnmarshalDecode(d, &m.OptionalDependencies)
		case "typescript":
			return json.UnmarshalDecode(d, &m.TypeScript)
		}
		return d.SkipValue()
	})
}

func (t *typeScriptFields) UnmarshalJSONFrom(d *json.Decoder) error {
	return d.Fields(func(name string) error {
		if name == "contentMapper" {
			return json.UnmarshalDecode(d, &t.ContentMapper)
		}
		return d.SkipValue()
	})
}

func (c *ContentMapperFields) UnmarshalJSONFrom(d *json.Decoder) error {
	return d.Fields(func(name string) error {
		switch name {
		case "exec":
			return json.UnmarshalDecode(d, &c.Exec)
		case "compilerOptions":
			return json.UnmarshalDecode(d, &c.CompilerOptions)
		case "dynamicConfig":
			return json.UnmarshalDecode(d, &c.DynamicConfig)
		case "outputExtensions":
			return json.UnmarshalDecode(d, &c.OutputExtensions)
		}
		return d.SkipValue()
	})
}

func Parse(data []byte) (Fields, error) {
	var parsed manifest
	if err := json.Unmarshal(data, &parsed); err != nil {
		return Fields{}, err
	}
	typeScript, _ := parsed.TypeScript.GetValue()
	return Fields{
		HeaderFields:     parsed.HeaderFields,
		PathFields:       parsed.PathFields,
		DependencyFields: parsed.DependencyFields,
		ContentMapper:    typeScript.ContentMapper,
	}, nil
}

func (e *Expected[T]) ExpectedJSONType() string {
	switch any(*new(T)).(type) {
	case string:
		return "string"
	case bool:
		return "boolean"
	case []string:
		return "array"
	case map[string]string:
		return "object"
	}
	return "unknown"
}
