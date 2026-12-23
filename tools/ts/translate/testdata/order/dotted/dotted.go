// Package dotted is imported with a dot, so nothing names it.
package dotted

import "slop/translate/testdata/order/notes"

const Dots = 3

func init() { notes.Add("dotted") }
