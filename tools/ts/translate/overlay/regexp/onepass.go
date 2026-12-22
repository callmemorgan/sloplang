package regexp

import (
	"io"
	"regexp/syntax"
)

// This is Go's own matcher with breaks in place of its gotos.
func (re *Regexp) doOnePass(ir io.RuneReader, ib []byte, is string, pos, ncap int, dstCap []int) []int {
	startCond := re.cond
	if startCond == ^syntax.EmptyOp(0) { // impossible
		return nil
	}

	m := newOnePassMachine()
	if cap(m.matchcap) < ncap {
		m.matchcap = make([]int, ncap)
	} else {
		m.matchcap = m.matchcap[:ncap]
	}

	matched := false
	for i := range m.matchcap {
		m.matchcap[i] = -1
	}

	i, _ := m.inputs.init(ir, ib, is)

	r, r1 := endOfText, endOfText
	width, width1 := 0, 0
	r, width = i.step(pos)
	if r != endOfText {
		r1, width1 = i.step(pos + width)
	}
	var flag lazyFlag
	if pos == 0 {
		flag = newLazyFlag(-1, r)
	} else {
		flag = i.context(pos)
	}
	pc := re.onepass.Start
	failed := false
	inst := &re.onepass.Inst[pc]
	// If there is a simple literal prefix, skip over it.
	if pos == 0 && flag.match(syntax.EmptyOp(inst.Arg)) &&
		len(re.prefix) > 0 && i.canCheckPrefix() {
		// Match requires literal prefix; fast search for it.
		if !i.hasPrefix(re) {
			failed = true
		} else {
			pos += len(re.prefix)
			r, width = i.step(pos)
			r1, width1 = i.step(pos + width)
			flag = i.context(pos)
			pc = int(re.prefixEnd)
		}
	}
match:
	for !failed {
		inst = &re.onepass.Inst[pc]
		pc = int(inst.Out)
		switch inst.Op {
		default:
			panic("bad inst")
		case syntax.InstMatch:
			matched = true
			if len(m.matchcap) > 0 {
				m.matchcap[0] = 0
				m.matchcap[1] = pos
			}
			break match
		case syntax.InstRune:
			if !inst.MatchRune(r) {
				break match
			}
		case syntax.InstRune1:
			if r != inst.Rune[0] {
				break match
			}
		case syntax.InstRuneAny:
			// Nothing
		case syntax.InstRuneAnyNotNL:
			if r == '\n' {
				break match
			}
		// peek at the input rune to see which branch of the Alt to take
		case syntax.InstAlt, syntax.InstAltMatch:
			pc = int(onePassNext(inst, r))
			continue
		case syntax.InstFail:
			break match
		case syntax.InstNop:
			continue
		case syntax.InstEmptyWidth:
			if !flag.match(syntax.EmptyOp(inst.Arg)) {
				break match
			}
			continue
		case syntax.InstCapture:
			if int(inst.Arg) < len(m.matchcap) {
				m.matchcap[inst.Arg] = pos
			}
			continue
		}
		if width == 0 {
			break
		}
		flag = newLazyFlag(r, r1)
		pos += width
		r, width = r1, width1
		if r != endOfText {
			r1, width1 = i.step(pos + width)
		}
	}

	if !matched {
		freeOnePassMachine(m)
		return nil
	}

	dstCap = append(dstCap, m.matchcap...)
	freeOnePassMachine(m)
	return dstCap
}

// The backtracking matcher is an optimization that also uses goto. Without it
// every pattern takes the general matcher, which finds the same results.
func maxBitStateLen(prog *syntax.Prog) int { return 0 }

func (re *Regexp) backtrack(ib []byte, is string, pos int, ncap int, dstCap []int) []int {
	panic("backtracking matcher left out")
}

// The original starts over with goto.
func (m *machine) add(q *queue, pc uint32, pos int, cap []int, cond *lazyFlag, t *thread) *thread {
	for {
		if pc == 0 {
			return t
		}
		if j := q.sparse[pc]; j < uint32(len(q.dense)) && q.dense[j].pc == pc {
			return t
		}

		j := len(q.dense)
		q.dense = q.dense[:j+1]
		d := &q.dense[j]
		d.t = nil
		d.pc = pc
		q.sparse[pc] = uint32(j)

		i := &m.p.Inst[pc]
		switch i.Op {
		default:
			panic("unhandled")
		case syntax.InstFail:
			// nothing
		case syntax.InstAlt, syntax.InstAltMatch:
			t = m.add(q, i.Out, pos, cap, cond, t)
			pc = i.Arg
			continue
		case syntax.InstEmptyWidth:
			if cond.match(syntax.EmptyOp(i.Arg)) {
				pc = i.Out
				continue
			}
		case syntax.InstNop:
			pc = i.Out
			continue
		case syntax.InstCapture:
			if int(i.Arg) < len(cap) {
				opos := cap[i.Arg]
				cap[i.Arg] = pos
				m.add(q, i.Out, pos, cap, cond, nil)
				cap[i.Arg] = opos
			} else {
				pc = i.Out
				continue
			}
		case syntax.InstMatch, syntax.InstRune, syntax.InstRune1, syntax.InstRuneAny, syntax.InstRuneAnyNotNL:
			if t == nil {
				t = m.alloc(i)
			} else {
				t.inst = i
			}
			if len(cap) > 0 && &t.cap[0] != &cap[0] {
				copy(t.cap, cap)
			}
			d.t = t
			t = nil
		}
		return t
	}
}
