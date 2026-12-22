// Package godebug always picks Go's current behavior.
package godebug

type Setting struct{ name string }

func New(name string) *Setting    { return &Setting{name} }
func (s *Setting) Name() string   { return s.name }
func (s *Setting) String() string { return s.name + "=" }
func (s *Setting) Value() string  { return "" }
func (s *Setting) IncNonDefault() {}
