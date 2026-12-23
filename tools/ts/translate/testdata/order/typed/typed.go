// Package typed only gives a field its type.
package typed

import "slop/translate/testdata/order/notes"

type T int

func init() { notes.Add("typed") }
