package time

//slop:isize(unix_seconds())
func seconds() int

//slop:isize(monotonic_ms())
func milliseconds() int

//slop:clock_text()
func clockText() string

// started is the time in nanoseconds when the count of milliseconds was 0, or
// 0 before anyone asked for more than seconds.
var started int64

// Precise makes Now count milliseconds from here on, and learns the local
// time zone.
func Precise() {
	if started != 0 {
		return
	}
	// The text is like 1798000000123456789 -0800.
	n, zone, sign := int64(0), 0, 0
	for _, c := range []byte(clockText()) {
		switch {
		case c == '-':
			sign = -1
		case c == '+':
			sign = 1
		case c >= '0' && c <= '9' && sign == 0:
			n = n*10 + int64(c-'0')
		case c >= '0' && c <= '9':
			zone = zone*10 + int(c-'0')
		}
	}
	started = n - int64(milliseconds())*1e6
	localLoc = *FixedZone("", sign*(zone/100*60+zone%100)*60)
}

func Now() Time {
	if started == 0 {
		return Unix(int64(seconds()), 0)
	}
	// A file written before this moment must not look newer than it.
	return Unix(0, started+int64(milliseconds()+1)*1e6)
}

func Since(t Time) Duration { return Now().Sub(t) }
func Until(t Time) Duration { return t.Sub(Now()) }
func Sleep(d Duration)      {}
func (l *Location) get() *Location {
	if l == nil {
		return &utcLoc
	}
	return l
}
