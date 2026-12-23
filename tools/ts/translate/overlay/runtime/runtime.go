package runtime

func GC()                      {}
func ReadMemStats(m *MemStats) {}

// Nothing here knows where a call came from. Go allows that answer.
func Caller(skip int) (pc uintptr, file string, line int, ok bool) { return }
func Callers(skip int, pc []uintptr) int                           { return 0 }
func CallersFrames(callers []uintptr) *Frames                      { return new(Frames) }
func (f *Frames) Next() (frame Frame, more bool)                   { return }
