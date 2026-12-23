package flag

import (
	"fmt"
	"slop"
)

// isZeroValue says whether a flag's default is worth showing. Like Go, it asks
// a zero value of the same type for its text.
func isZeroValue(flag *Flag, value string) (ok bool, err error) {
	return value == slop.Zero(flag.Value).(Value).String(), nil
}

// set is Go's own code, except that it doesn't look up which line called it.
func (f *FlagSet) set(name, value string) error {
	flag, ok := f.formal[name]
	if !ok {
		// Defining the flag after this is a mistake.
		if f.undef == nil {
			f.undef = map[string]string{}
		}
		f.undef[name] = "?:0"
		return fmt.Errorf("no such flag -%v", name)
	}
	err := flag.Value.Set(value)
	if err != nil {
		return err
	}
	if f.actual == nil {
		f.actual = make(map[string]*Flag)
	}
	f.actual[name] = flag
	return nil
}
