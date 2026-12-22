package tspath

import "github.com/microsoft/TypeScript/tsc/internal/json"

func (x SourceMapLocation) MarshalJSON() ([]byte, error) { return json.Marshal(string(x)) }
