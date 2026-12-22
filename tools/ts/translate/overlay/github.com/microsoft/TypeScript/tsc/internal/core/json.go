package core

import "strconv"

// These have no JSON methods of their own, and the JSON package here does
// without reflection.
func number(n int32) ([]byte, error) { return []byte(strconv.Itoa(int(n))), nil }

func (x JsxEmit) MarshalJSON() ([]byte, error)      { return number(int32(x)) }
func (x ModuleKind) MarshalJSON() ([]byte, error)   { return number(int32(x)) }
func (x NewLineKind) MarshalJSON() ([]byte, error)  { return number(int32(x)) }
func (x ScriptTarget) MarshalJSON() ([]byte, error) { return number(int32(x)) }
