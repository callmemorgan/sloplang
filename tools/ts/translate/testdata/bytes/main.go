// Exercises bytes, which are packed eight to a word, and other values whose
// layout matters.
package main

import (
	"bytes"
	"fmt"
	"math"
	"os"
	"slices"
	"strings"
	"unsafe"
)

type header struct {
	magic [5]byte
	kind  byte
	body  []byte
}

type key struct{ n int }

func fill(n int) []byte {
	b := make([]byte, n)
	for i := range b {
		b[i] = byte(i*7 + 1)
	}
	return b
}

// parts copies and clears every short range at every offset in a word.
func parts() {
	sum := 0
	for from := range 10 {
		for to := range 10 {
			for n := range 21 {
				a, b := fill(40), fill(40)
				copy(a[to:], a[from:from+n])
				for i, c := range slices.Clone(b[from : from+n]) {
					b[to+i] = c
				}
				if !bytes.Equal(a, b) {
					fmt.Println("copy", from, to, n)
				}
				clear(a[from : from+n])
				for i, c := range a {
					sum = sum*31 + int(c) + i
				}
			}
		}
	}
	fmt.Println(sum)
}

func grow() {
	b := fill(13)
	c := b[3:7]
	c = append(c, 'x')
	d := append(b[5:9:9], "yz"...)
	c[0]++
	fmt.Println(b, c, d, len(c), cap(c), len(d))
	b = append(b[:2], append([]byte("mid"), b[2:]...)...)
	fmt.Printf("%q %x %s\n", b, b[1:4], b[2:5])
	b = append(b, make([]byte, 5)...)
	b = slices.Insert(b, 1, 9, 8, 7)
	b = append(append(b, 1, 2, 3, 4, 5, 6, 7), pair()...)
	fmt.Println(count(pairs()), count(1, 2, 3), b)
	b = slices.Delete(b, 4, 6)
	slices.Sort(b[2:])
	i, ok := slices.BinarySearch(b[2:], 50)
	fmt.Println(b, i, ok, bytes.IndexByte(b, 7), bytes.Contains(b, []byte{8, 9}))
}

func pair() []byte               { return []byte{250, 251} }
func pairs() (x, y byte)         { return 3, 4 }
func count(bs ...byte) (sum int) { return int(bs[0])*100 + int(bs[1])*10 + len(bs) }

func bump(p *byte) { *p += 250 }

func fields() {
	h := header{kind: 200, body: []byte{1, 2, 3}}
	copy(h.magic[1:], "abcdef")
	g := h
	bump(&g.kind)
	bump(&g.magic[2])
	bump(&g.body[1])
	p := &g.magic[4]
	*p = 'z'
	fmt.Println(h.magic[:], h.kind, h.body, g.magic[:], g.kind, g.body)
	fmt.Println(h.magic == g.magic, g.magic == [5]byte{0, 'a', 92, 'c', 'z'})
	grid := [3][2]byte{{1, 2}, {3, 4}}
	row := grid[1]
	row[0] = 9
	grid[2] = row
	set := map[[2]byte]int{row: 1}
	set[grid[2]]++
	fmt.Println(grid[0][:], grid[1][:], grid[2][:], len(set), set[[2]byte{9, 4}])
}

// raw walks through memory the way hash functions do.
func raw() {
	b := fill(24)
	sum := 0
	for i := range uintptr(24) {
		p := (*byte)(unsafe.Pointer(uintptr(unsafe.Pointer(&b[0])) + i))
		sum = sum*3 + int(*p)
	}
	words := (*[8]byte)(unsafe.Pointer(&b[8]))
	words[1]++
	h := header{kind: 7}
	same := (*header)(unsafe.Pointer(&h))
	same.kind++
	fmt.Println(sum, words[:], b[9], h.kind, unsafe.String(&b[9], 5))
}

func aliases() {
	l := []string{"a", "b", "c", "d"}
	l = append(l[:1], "x", l[1], l[2])
	fmt.Println(l, len(l))
	m := map[key]string{{1}: "one"}
	m[key{2}] = "two"
	_, no := m[key{3}]
	fmt.Println(m[key{1}], m[key{2}], no, len(m))
}

func wraps(n int, small int32) {
	fmt.Println(n+1, n*3, -(-n - 1), -small, small-1, int64(n)+int64(n))
	h := 0
	for _, c := range "a hash that overflows" {
		h = h*1000003 ^ int(c)
	}
	fmt.Println(h, uint32(h), h>>7)
}

func builds() {
	var b strings.Builder
	for i := range 6 {
		b.WriteByte(byte('0' + i))
		b.WriteRune('é' + rune(i)*300)
		fmt.Fprintf(&b, "[%d]", i)
		if i%2 == 0 {
			fmt.Print(b.Len(), b.String(), " ")
		}
	}
	fmt.Println()
	b.Reset()
	b.WriteString("again")
	fmt.Println(b.String(), string([]rune("dé✓")[1:]), len([]rune("✓a")), string(rune(233)))
}

func files() {
	const name = "bytes-test.tmp"
	for _, mode := range []os.FileMode{0o644, 0o755, 0o600} {
		fmt.Println(os.WriteFile(name, fill(23)[1:12], mode))
		b, err := os.ReadFile(name)
		fmt.Println(b, err)
		os.Remove(name)
	}
	_, err := os.ReadFile("no such file")
	fmt.Println(err, os.IsNotExist(err))
	_, err = os.ReadFile("/")
	fmt.Println(err)
}

func main() {
	parts()
	grow()
	fields()
	raw()
	aliases()
	wraps(math.MaxInt, math.MinInt32)
	builds()
	converts()
	files()
}
