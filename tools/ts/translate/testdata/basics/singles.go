package main

import (
	"errors"
	"fmt"
	"math"
	"math/rand"
	"strconv"
	"unsafe"
)

type degrees float32

type point struct{ x, y float32 }

func (d degrees) half() degrees { return d / 2 }

func total[T ~float32 | ~float64](xs ...T) (sum T) {
	for _, x := range xs {
		sum += x
	}
	return
}

// singles covers 32-bit floats, which round after every step.
func singles() {
	bits := func(h uint64, fs ...float32) uint64 {
		for _, f := range fs {
			h = h*1000003 + uint64(math.Float32bits(f))
		}
		return h
	}
	r := rand.New(rand.NewSource(3))
	var near, steps, whole, text uint64
	for i := range 20000 {
		// Around the range of a float32, with many numbers halfway between two.
		size, rest := uint64(r.Intn(320))+1023-170, r.Uint64()&(1<<52-1)
		if i%4 > 0 {
			rest = rest&^(1<<29-1) | (1<<28 + uint64(i%4) - 2)
		}
		f := float32(math.Float64frombits(r.Uint64()&(1<<63) | size<<52 | rest))
		near = bits(near, f)

		a := math.Float32frombits(r.Uint32() &^ (1 << 30))
		b := math.Float32frombits(math.Float32bits(a)&^(1<<23-1) | r.Uint32()&(1<<23-1))
		c := a
		c -= b
		c++
		// Require two roundings even when Go can fuse multiply and add.
		steps = bits(steps, a+b, a*b, a/b, -c, float32(a*b)+c)

		n := r.Uint64() >> r.Intn(64)
		if i%3 == 0 {
			n = 1<<63 | 1<<39 | n&3
		}
		whole = bits(whole, float32(n), float32(int64(n)), float32(int32(n)), float32(byte(n)))

		s := strconv.FormatFloat(float64(f), 'g', -1, 32)
		back, _ := strconv.ParseFloat(s, 32)
		text = bits(text, float32(back)) + uint64(len(s))
	}
	fmt.Println(near, steps, whole, text)

	x, y := float32(0.1), float32(0.2)
	fmt.Println(x, x+y, x*y, x/y, float64(x), float64(x+y), x+y == 0.3, float64(x) == 0.1)
	fmt.Println(any(x) == any(float32(0.1)), any(x) == any(0.1), []any{x, float64(x)}, map[float32]int{0.1: 7}[x])
	fmt.Printf("%v %g %.3f %e %6.2f|%-6v|%b %x %T\n", x, x, x, x, x, x, x, x, x)
	fmt.Println(degrees(33.3).half(), float32(16777217), float32(1<<24)+1, total(x, y, 0.7), total(0.1, 0.2, 0.7))
	var most float32 = math.MaxFloat32
	fmt.Println(most*2, most+1, float32(1e-45), float32(1e-46), math.Float32frombits(1<<31), -1/math.Float32frombits(1<<31))
	fmt.Println(math.Float32bits(float32(math.NaN())), math.Float32bits(float32(math.Inf(-1))), math.Float32frombits(0x7f800001))
	for _, s := range []string{"3.1415926535", "1e40", "-0", "0x1p-3", "3.4028236e38", "1.17549435e-38", "x"} {
		f, err := strconv.ParseFloat(s, 32)
		fmt.Println(f, float32(f), errors.Is(err, strconv.ErrRange), err)
	}
	fmt.Println(float32(r.Intn(1000))/7, float32(math.Sqrt(2)), int(y*14), byte(y*1003))
	// Another view of the same numbers is fine.
	flat := []float32{1, 2, 3, 4}
	p, row := (*point)(unsafe.Pointer(&flat[1])), (*[2]float32)(unsafe.Pointer(&flat[2]))
	p.y, row[1] = 0.1, 0.2
	fmt.Println(p.x, row[0], *(*float32)(unsafe.Pointer(p)), flat[2] == x, flat[3] == y)
	both := (*struct {
		first, second uint64
		x             float32
	})(unsafe.Pointer(&struct {
		id [16]byte
		x  float32
	}{[16]byte{0: 7, 8: 9}, 1.5}))
	fmt.Println(both.first, both.second, both.x)
}
