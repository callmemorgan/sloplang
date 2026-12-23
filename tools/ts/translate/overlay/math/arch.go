package math

// Go reads the bits of a number through its address. Here that would take new
// memory on every call, and a float32 doesn't have its 32 bits in memory.
//
//slop:u64(f64_word(f))
func Float64bits(f float64) uint64

//slop:word_f64(usize(b))
func Float64frombits(b uint64) float64

//slop:single_bits(f)
func Float32bits(f float32) uint32

//slop:bits_single(b)
func Float32frombits(b uint32) float32

// The steps below are those of Go's assembly for x86-64, because the plain
// versions of Exp and Log can differ from it in the last digit. Pow and others
// use them too.
const (
	haveArchExp = true
	haveArchLog = true
)

func archExp(x float64) float64 {
	switch {
	case x != x || x > MaxFloat64:
		return x
	case x < -746:
		return 0
	case x > 7.09782712893384e+02:
		return Inf(1)
	}
	k := RoundToEven(1.4426950408889634073599246810018920 * x)
	x = FMA(-k, 0.69314718055966295651160180568695068359375, x)
	x = FMA(-k, 0.28235290563031577122588448175013436025525412068e-12, x) * 0.0625
	y := FMA(x, 2.4801587301587301587e-5, 1.9841269841269841270e-4)
	y = FMA(x, y, 1.3888888888888888889e-3)
	y = FMA(x, y, 8.3333333333333333333e-3)
	y = FMA(x, y, 4.1666666666666666667e-2)
	y = FMA(x, y, 1.6666666666666666667e-1)
	y = FMA(x, y, 0.5)
	y = FMA(x, y, 1)
	x *= y
	x *= x + 2
	x *= x + 2
	x *= x + 2
	x = FMA(x+2, x, 1)
	switch e := int(k) + 1023; {
	case e >= 0x7FF:
		return Inf(1)
	case e > 0:
		return x * Float64frombits(uint64(e)<<52)
	case e < -52:
		return 0
	default:
		return x * Float64frombits(uint64(e+1022)<<52) * 0x1p-1022
	}
}

func archLog(x float64) float64 {
	switch {
	case x == 0:
		return Inf(-1)
	case x < 0:
		return NaN()
	case x != x || x > MaxFloat64:
		return x
	}
	b := Float64bits(x)
	f, k := Float64frombits(b&(1<<52-1)|0x3FE<<52), float64(int(b>>52)-0x3FE)
	if f < Sqrt2/2 {
		f, k = f*2, k-1
	}
	f--
	s := f / (2 + f)
	s2 := s * s
	s4 := s2 * s2
	t1 := s2 * (6.666666666666735130e-01 + s4*(2.857142874366239149e-01+s4*(1.818357216161805012e-01+s4*1.479819860511658591e-01)))
	t2 := s4 * (3.999999999940941908e-01 + s4*(2.222219843214978396e-01+s4*1.531383769920937332e-01))
	h := 0.5 * f * f
	return k*6.93147180369123816490e-01 - ((h - (s*(h+(t1+t2)) + k*1.90821492927058770002e-10)) - f)
}
