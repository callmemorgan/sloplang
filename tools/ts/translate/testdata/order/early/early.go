// Package early starts after alpha, because it has to wait for a map.
package early

import (
	"slop/translate/testdata/order/notes"
	"slop/translate/testdata/order/words"
	"slop/translate/testdata/order/zeta"
)

var table = zeta.Table

func init() { notes.Add(words.Of["early"] + ", " + table[1]) }
