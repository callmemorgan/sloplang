// Package aged starts late, because it has to wait for Go's own package sync.
package aged

import (
	"sync"

	"slop/translate/testdata/order/notes"
)

var lock sync.Mutex

func init() {
	if lock.TryLock() {
		notes.Add("aged")
	}
}
