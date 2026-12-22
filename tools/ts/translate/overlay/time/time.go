package time

//slop:isize(unix_seconds())
func seconds() int

func Now() Time             { return Unix(int64(seconds()), 0) }
func Since(t Time) Duration { return Now().Sub(t) }
func Until(t Time) Duration { return t.Sub(Now()) }
func Sleep(d Duration)      {}
func (l *Location) get() *Location {
	if l == nil {
		return &utcLoc
	}
	return l
}
