// Package alpha reads what an init function has set.
package alpha

import (
	"slop/translate/testdata/order/notes"
	_ "slop/translate/testdata/order/omega"
	"slop/translate/testdata/order/zeta"
)

var N = notes.Of("notes")

func init() {
	N += notes.Add(zeta.Table[1])
	zeta.Table[1] = "changed"
}
