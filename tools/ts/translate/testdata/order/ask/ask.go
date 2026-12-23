// Package ask starts late, because it has to wait for package yes.
package ask

import (
	"slop/translate/testdata/order/notes"
	"slop/translate/testdata/order/yes"
)

func init() { notes.Add("ask, " + yes.Copy.(string)) }
