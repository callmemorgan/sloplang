package flag

import (
	"fmt"
	"os"
	"slop"
	"strings"
)

// isZeroValue says whether a flag's default is worth showing. Like Go, it asks
// a zero value of the same type for its text. That can go wrong for a type of
// the program's own, so a copy of the program tries it first.
func isZeroValue(flag *Flag, value string) (ok bool, err error) {
	name := strings.TrimPrefix(slop.TypeName(flag.Value), "*")
	zero := slop.Zero(flag.Value).(Value)
	if strings.HasPrefix(name, "flag.") {
		return value == zero.String(), nil
	}
	_, ok = slop.Copies(1, func(int) string {
		defer func() {
			if slop.Thrown() != nil {
				os.Exit(2)
			}
		}()
		return zero.String()
	})
	if !ok {
		return false, fmt.Errorf("panic calling String method on zero %v for flag %s", name, flag.Name)
	}
	return value == zero.String(), nil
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
