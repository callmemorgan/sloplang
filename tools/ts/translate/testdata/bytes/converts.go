package main

import (
	"encoding/binary"
	"fmt"
	"slices"
	"strings"
)

type id [4]byte
type level uint8
type box struct {
	a  byte
	ar [3]level
	l  level
}

func (l level) String() string { return strings.Repeat("*", int(l)) }
func set(p *level, v level)    { *p = v }
func arr(a id) [4]byte         { a[0]++; return a }
func each(f func(int, byte) bool) {
	for i := range 3 {
		if !f(i, byte(i+250)) {
			return
		}
	}
}
func ptr() *byte { b := byte(9); return &b }

func converts() {
	b := []byte("hello world")
	a := [4]byte(b[1:5])
	c4 := arr(a)
	fmt.Println(a[:], c4[:], [3]int(slices.Repeat([]int{4, 5}, 2))[2])
	n := id(b[3:7])
	fmt.Println(string(n[:]))
	p := (*[4]byte)([]byte{1, 2, 3, 4, 5})
	p[1] = 7
	for i, c := range p {
		fmt.Print(i, c, " ")
	}
	var x any = a
	y, ok := x.([4]byte)
	fmt.Println(x == any(a), x == any([4]byte{}), y[1], ok)
	ls := []level{3, 1, 2}
	slices.Sort(ls)
	set(&ls[1], 5)
	bx := box{ar: [3]level{1, 2, 3}, l: 4}
	set(&bx.l, 2)
	set(&bx.ar[1], bx.l+1)
	fmt.Println(ls[0], ls[1], len(ls), bx.l, bx.ar[1], bx.ar[2])
	each(func(i int, c byte) bool { b[i] = c; return c < 251 })
	fmt.Println(b[:4], *ptr())
	m := map[id]string{n: "n"}
	fmt.Println(m[id(b[3:7])], m[id{}] == "")
	buf := binary.LittleEndian.AppendUint32(nil, 0xdeadbeef)
	buf = binary.BigEndian.AppendUint16(buf, 0x1234)
	fmt.Println(buf, binary.BigEndian.Uint32(buf[1:]))
	grid := make([][4]byte, 3)
	grid[1][2] = 5
	g := &grid[1][2]
	*g++
	copy(grid[2][:], grid[1][1:])
	fmt.Println(grid[1][:], grid[2][:], *g)
	c := make(chan byte, 2)
	c <- 200
	fmt.Println(<-c)
	bs := [][]byte{[]byte("a"), nil, {}, []byte("bc")}
	fmt.Println(string(slices.Concat(bs...)), bs[1] == nil, bs[2] == nil)
	var e []byte
	for range 20 {
		e = append(e, byte(len(e)))
	}
	e = append(e[:3], e[10:]...)
	e = append(e, "xyz"...)
	fmt.Println(e, max(e[1], 3), slices.Index(e, 'y'), slices.Contains(e, 200))
	f := func(l ...level) (t level) {
		for _, x := range l {
			t += x
		}
		return
	}
	fmt.Println(int(f(ls...)), int(f(1, 2, 250, 9)))
}
