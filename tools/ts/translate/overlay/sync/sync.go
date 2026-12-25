// Package sync for a program with one thread.
package sync

import "slop"

type Locker interface {
	Lock()
	Unlock()
}

// fatal stops the program. No recover can catch that.
//
//slop:trap(why)
func fatal(why string)

// Locking never waits, but TryLock has to know who holds what.
type Mutex struct{ held int }

func (m *Mutex) Lock() { m.held++ }

func (m *Mutex) Unlock() {
	if m.held == 0 {
		fatal("sync: unlock of unlocked mutex")
	}
	m.held--
}

func (m *Mutex) TryLock() bool {
	if m.held > 0 {
		return false
	}
	m.held++
	return true
}

type RWMutex struct{ held int } // one for each reader and writing for a writer

const writing = 1 << 32

func (m *RWMutex) Lock()  { m.held += writing }
func (m *RWMutex) RLock() { m.held++ }

func (m *RWMutex) Unlock() {
	if m.held < writing {
		fatal("sync: Unlock of unlocked RWMutex")
	}
	m.held -= writing
}

func (m *RWMutex) RUnlock() {
	if m.held%writing == 0 {
		fatal("sync: RUnlock of unlocked RWMutex")
	}
	m.held--
}

func (m *RWMutex) TryLock() bool {
	if m.held > 0 {
		return false
	}
	m.held = writing
	return true
}

func (m *RWMutex) TryRLock() bool {
	if m.held >= writing {
		return false
	}
	m.held++
	return true
}

type reader struct{ m *RWMutex }

func (r reader) Lock()   { r.m.RLock() }
func (r reader) Unlock() { r.m.RUnlock() }

func (m *RWMutex) RLocker() Locker { return reader{m} }

type Once struct{ done bool }

func (o *Once) Do(f func()) {
	if !o.done {
		o.done = true
		f()
	}
}

// oneCall remembers how the only call of a function ended.
type oneCall struct {
	made, done bool
	thrown     any
}

// run calls f the first time. After that it only panics as f did.
func (c *oneCall) run(f func()) {
	if c.made {
		if c.thrown == nil {
			fatal("deadlock") // f hasn't returned yet, and Go would wait for it.
		}
		slop.Throw(c.thrown)
		return
	}
	c.made = true
	defer func() { c.thrown = slop.Thrown() }()
	f()
	c.done = true
}

func OnceFunc(f func()) func() {
	var c oneCall
	return func() {
		if !c.done {
			c.run(f)
		}
	}
}

func OnceValue[T any](f func() T) func() T {
	var c oneCall
	var v T
	return func() T {
		if !c.done {
			c.run(func() { v = f() })
		}
		return v
	}
}

func OnceValues[T, U any](f func() (T, U)) func() (T, U) {
	var c oneCall
	var v T
	var u U
	return func() (T, U) {
		if !c.done {
			c.run(func() { v, u = f() })
		}
		return v, u
	}
}

type WaitGroup struct{ n int }

func (w *WaitGroup) Add(n int) {
	w.n += n
	if w.n < 0 {
		panic("sync: negative WaitGroup counter")
	}
}

func (w *WaitGroup) Done()       { w.Add(-1) }
func (w *WaitGroup) Wait()       {}
func (w *WaitGroup) Go(f func()) { go f() }

type Pool struct {
	New  func() any
	kept []any
	from uint
}

// shares changes when copies of the program start to share memory, in each of
// the copies and when they are done.
//
//slop:heap_get(self.h,37)
func shares() uint

// fresh forgets what the pool kept before that. Otherwise several copies could
// use the same thing, or it could be gone with the work of copies that failed.
func (p *Pool) fresh() {
	if now := shares(); p.from != now {
		p.from, p.kept = now, nil
	}
}

func (p *Pool) Get() any {
	p.fresh()
	if n := len(p.kept); n > 0 {
		x := p.kept[n-1]
		p.kept = p.kept[:n-1]
		return x
	}
	if p.New == nil {
		return nil
	}
	return p.New()
}

func (p *Pool) Put(x any) {
	if x != nil {
		p.fresh()
		p.kept = append(p.kept, x)
	}
}

type Map struct{ m map[any]any }

func (m *Map) Load(k any) (any, bool) {
	v, ok := m.m[k]
	return v, ok
}

func (m *Map) Store(k, v any) {
	if m.m == nil {
		m.m = map[any]any{}
	}
	m.m[k] = v
}

func (m *Map) LoadOrStore(k, v any) (any, bool) {
	if x, ok := m.m[k]; ok {
		return x, true
	}
	m.Store(k, v)
	return v, false
}

func (m *Map) LoadAndDelete(k any) (any, bool) {
	v, ok := m.m[k]
	delete(m.m, k)
	return v, ok
}

func (m *Map) Delete(k any) { delete(m.m, k) }

func (m *Map) Swap(k, v any) (any, bool) {
	old, ok := m.m[k]
	m.Store(k, v)
	return old, ok
}

func (m *Map) holds(k, old any) bool {
	v, ok := m.m[k]
	return ok && v == old
}

func (m *Map) CompareAndSwap(k, old, v any) bool {
	ok := m.holds(k, old)
	if ok {
		m.m[k] = v
	}
	return ok
}

func (m *Map) CompareAndDelete(k, old any) bool {
	ok := m.holds(k, old)
	if ok {
		delete(m.m, k)
	}
	return ok
}

func (m *Map) Range(f func(k, v any) bool) {
	for k, v := range m.m {
		if !f(k, v) {
			return
		}
	}
}

func (m *Map) Clear() { clear(m.m) }
