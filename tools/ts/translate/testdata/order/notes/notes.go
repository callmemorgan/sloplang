// Package notes remembers in which order the other packages start.
package notes

var (
	List  []string
	table = map[string]int{}
)

func init() { table["notes"] = Add("notes") }

func Add(s string) int {
	List = append(List, s)
	return len(List)
}

func Of(s string) int { return table[s] }

type Kind int

// Kept returns the addresses of two variables.
func Kept[T any](x any) (*T, *int) {
	switch n := len(List); x := x.(type) {
	case T:
		return &x, &n
	}
	return nil, nil
}
