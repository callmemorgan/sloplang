// Package able starts early, because it doesn't have to wait for package zero.
package able

import (
	"slop/translate/testdata/order/notes"
	"slop/translate/testdata/order/zero"
)

func init() { notes.Add("able, " + zero.One.Name) }
