// Package beta has no names. Programs import it for what it does at the start.
package beta

import "slop/translate/testdata/order/notes"

var _ = notes.Add("beta's _")

func init() { notes.Add("beta") }
func init() { notes.Add("beta again") }
