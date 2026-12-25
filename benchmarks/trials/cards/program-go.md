# Go card: programs

## Answer and build
Reply with one complete program in one fenced code block. It becomes a single file `program.go` in `package main`, built with `go build program.go` on a recent Go version. Only the standard library is available, without cgo. An unused import or local variable is a build error.

## Input and output
- `io.ReadAll(os.Stdin)` returns all of stdin as a `[]byte`.
- `bufio.Scanner` reads lines without the `\n` and drops a `\r` before it. It gives no extra line after a final newline. A line longer than 64 KiB makes `Scan` return false, so set a larger buffer.
- `strings.Split(text, "\n")` does give an empty last piece after a final newline.
- `os.Args[1:]` holds the arguments without the program name.
- `fmt.Println` isn't buffered. For much output use a `bufio.Writer` and call `Flush` before the program ends.
- `os.Exit(1)` ends the program at once and skips deferred calls, so flush first. `fmt.Fprintln(os.Stderr, x)` writes to stderr.

```go
package main

import (
	"bufio"
	"fmt"
	"os"
)

func main() {
	in := bufio.NewScanner(os.Stdin)
	in.Buffer(make([]byte, 0, 1<<20), 1<<26)
	out := bufio.NewWriter(os.Stdout)
	defer out.Flush()
	for i := 0; in.Scan(); i++ {
		fmt.Fprintf(out, "%3d %-6s|%.2f|%04d\n", i, in.Text(), 1.5, 42)
	}
}
```

## Types and arithmetic
- Integers are `int8` to `int64`, `uint8` to `uint64`, `int` and `uint` (both 64 bits here). `byte` is `uint8` and `rune` is `int32`. There are no implicit conversions between them, so write `int64(n)`.
- Overflow of `+ - *` wraps without a message, and a conversion such as `uint8(x)` cuts off bits. Check with `math.MaxInt64` before you add, or use `math/big` or `bits.Mul64`. Dividing an integer by zero panics.
- `/` truncates toward zero and `%` takes the sign of the left side. Shifts bind as tightly as `*`, and `&` does too.
- `strconv.Atoi(s)` and `strconv.ParseInt(s, 10, 64)` accept a sign and return an error for spaces, an empty string or a value that doesn't fit. Call `strings.TrimSpace` first. `strconv.Itoa(n)` makes a string.
- A `string` holds bytes. `s[i]` is a `byte`, `len(s)` counts bytes and `for i, r := range s` decodes runes. `string(rune(65))` is `"A"`.
- Every variable starts at the zero value of its type, such as `0`, `""`, `false` or `nil`.

```go
package main

import "fmt"

type Size struct{ Wide, High int64 }

type Lamp int

const (
	Off Lamp = iota
	Dim
	Bright
)

func (s Size) Area() int64 { return s.Wide * s.High }

func main() {
	s := Size{Wide: 3, High: 4}
	fmt.Println(s.Area(), Dim, s == Size{3, 4})
	fmt.Printf("%v %+v\n", s, s)
}
```

## Control flow
- `if`, `for` and `switch` take no parentheses and always need braces, with `{` on the same line. There is no conditional expression.
- `for i := 0; i < n; i++`, `for i := range n`, `for cond` and `for` are the loop forms. Each pass has its own `i`.
- `switch` doesn't fall through. `case 1, 2:` covers several values, and `switch { case x > 3: ... }` tests conditions.
- A label such as `outer:` before a loop lets `break outer` and `continue outer` reach it.
- Functions return several values. Errors are ordinary results, checked with `if err != nil`. Make one with `fmt.Errorf("bad %q", s)`.
- `:=` declares a new variable, also inside an inner block where it hides the outer one. Use `=` to change the outer one.
- Stacks grow up to 1 GB, so deep recursion is fine.

## Collections
```go
package main

import (
	"cmp"
	"fmt"
	"maps"
	"slices"
	"strings"
)

func main() {
	v := []int64{5, -2, 9}
	v = append(v, 4)
	slices.SortFunc(v, func(a, b int64) int { return cmp.Compare(b, a) })
	grid := make([][]int, 2)
	for r := range grid {
		grid[r] = make([]int, 3)
	}
	grid[1][2] = 7
	stock := map[string]int{}
	stock["oak"]++
	for _, name := range slices.Sorted(maps.Keys(stock)) {
		fmt.Println(name, stock[name])
	}
	if _, ok := stock["elm"]; !ok {
		fmt.Println("missing", v, grid)
	}
	delete(stock, "oak")
	last := v[len(v)-1]
	v = v[:len(v)-1]
	parts := strings.Fields(" a  b ")
	var b strings.Builder
	for _, p := range parts {
		b.WriteString(p)
		b.WriteByte('-')
	}
	fmt.Println(last, b.String(), strings.Join(parts, "+"), min(3, 8))
}
```

- A `map` iterates in a random order that changes with each run. Sort the keys before printing.
- `slices.Sort` isn't stable. `slices.SortStableFunc` is. `container/heap` has a priority queue.
- Indexing past the end panics with exit status 2. Reading a missing map key gives the zero value.

## Common mistakes
- A slice shares its array with the slice it was cut from, so `append` or a write can change both. Use `slices.Clone(v)` for a copy.
- `v := slice[i]` and `for _, v := range slice` copy the element. Write to `slice[i]` to change it.
- Writing to a `nil` map panics. Create it with `make` or `map[string]int{}`.
- An element of a `map[string]Size` can't be changed in place. Assign the whole struct.
- `append` returns the new slice. Its result must be used.
- `fmt.Println(1e21, 2.0)` prints `1e+21 2`. Use `%.2f` or `strconv.FormatFloat` for a fixed form.

## Complete example
Each line changes a temperature that stays within 0 and 100. An argument can set the start.

```go
package main

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
)

type Kettle struct {
	heat  int64
	stops int
}

func (k *Kettle) warm(line string) error {
	change, err := strconv.ParseInt(line, 10, 32)
	if err != nil {
		return err
	}
	k.heat += change
	if k.heat < 0 || k.heat > 100 {
		k.heat = max(0, min(100, k.heat))
		k.stops++
	}
	return nil
}

func main() {
	k := Kettle{heat: 20}
	if len(os.Args) > 1 {
		k.heat, _ = strconv.ParseInt(os.Args[1], 10, 32)
	}
	in := bufio.NewScanner(os.Stdin)
	for in.Scan() {
		if k.warm(in.Text()) != nil {
			fmt.Println(in.Text())
			os.Exit(1)
		}
		fmt.Println(k.heat)
	}
	fmt.Println("stops", k.stops)
}
```
