// Package beta starts before the one that is only called beta.
package beta

import "slop/translate/testdata/order/notes"

func init() { notes.Add("beta-2") }
