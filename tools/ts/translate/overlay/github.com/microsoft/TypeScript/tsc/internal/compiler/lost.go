package compiler

import (
	"context"
	"maps"
	"slices"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/checker"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
	"slop"
)

// Go's checker finds each error only once, and it drops some of them. It keeps
// some kinds for the end of a file (see checker.WrittenLast) and drops any other
// one of those kinds that comes up while it writes them. It also drops an error
// that comes up while it writes a type into the text of a second one, if that came
// up while it wrote a type into the text of a third.
//
// Writing a type can bring up an error if it needs a type that nobody needed
// before. So a file can lose an error if the same checker looked at another file
// first. The rest of the program only notices an error that is dropped where it
// could happen in this run. CouldLose says whether it could happen in an ordinary
// run. It tries the places where a type was written with new checkers, which don't
// know anything yet.

// keptForLast gives the lowest bit of an error's key. It says whether the checker
// keeps the error for last.
func keptForLast(d *ast.Diagnostic) int {
	if checker.WrittenLast(d.Code()) {
		return 1
	}
	return 0
}

// mostTrials limits the trials. With more of them, starting over doesn't take much
// longer.
const mostTrials = 128

// Lost has what CouldLose needs to know.
type Lost struct {
	Keys map[tspath.PathKey][]int // the errors in each file, even if a comment hides them
	// Early has the files with an error that came up while an earlier file was
	// checked. Only such a file can lose one.
	Early  map[tspath.PathKey]bool
	Writes checker.Writes
	// Unknown has the files that changed after the first run and that nobody checks.
	// So there is no telling what they need now, or where a type is written in them.
	Unknown map[tspath.PathKey]bool
	// Tried has the pairs of files that CouldLose has tried, with how and with the
	// number of places in the first one.
	Tried map[string]int
}

func NewLost() Lost {
	return Lost{map[tspath.PathKey][]int{}, map[tspath.PathKey]bool{}, checker.Writes{}, map[tspath.PathKey]bool{}, map[string]int{}}
}

// Add adds what was found later.
func (l Lost) Add(found Lost) {
	maps.Copy(l.Keys, found.Keys)
	maps.Copy(l.Early, found.Early)
	addWrites(l.Writes, found.Writes)
}

// Next leaves out what is about files that aren't in the program any more, changed
// or were checked again.
func (l Lost) Next(old, p *Program, again, changed map[*ast.SourceFile]bool) {
	for path, file := range p.filesByPath {
		if old.filesByPath[path] != file && file != nil && p.SkipTypeChecking(file, false) {
			l.Unknown[path] = true
		}
	}
	maps.DeleteFunc(l.Unknown, func(path tspath.PathKey, _ bool) bool {
		return p.filesByPath[path] == nil || !p.SkipTypeChecking(p.filesByPath[path], false)
	})
	maps.DeleteFunc(l.Keys, func(path tspath.PathKey, _ []int) bool { return p.filesByPath[path] == nil })
	maps.DeleteFunc(l.Early, func(path tspath.PathKey, _ bool) bool {
		return p.filesByPath[path] == nil || changed[p.filesByPath[path]]
	})
	maps.DeleteFunc(l.Writes, func(at *ast.Node, _ int) bool {
		file := ast.GetSourceFileOfNode(at)
		return p.filesByPath[file.PathKey()] != file || again[file] && !p.SkipTypeChecking(file, false)
	})
}

// A trial is for places in one declaration or expression, or for a whole file. It
// goes wrong if the checker drops an error in one of the other files, because that
// could happen in an ordinary run then.
type trial struct {
	file int
	at   []*ast.Node
	lost []int
}

// These say how a pair of files was tried.
const (
	inWhole  = 1 << iota // The first file is checked before the other one.
	inText               // Another file needs something for a text.
	atTheEnd             // Another file does for the errors that are kept for last.
	manyWays
)

// CouldLose says why an ordinary run could lose one of the errors, or nothing if it
// can't. If changed isn't nil, this was settled before those files changed. Any error
// in one of the files in doubt counts as one that could come up early now.
func (p *Program) CouldLose(l Lost, changed, doubt map[*ast.SourceFile]bool) string {
	var wrong []int        // files with errors
	last := map[int]bool{} // whether they have one that the checker keeps for last
	var moved []int
	for i, file := range p.files {
		keys := l.Keys[file.PathKey()]
		if changed[file] || changed != nil && l.Unknown[file.PathKey()] {
			moved = append(moved, i)
		}
		if len(keys) == 0 || p.SkipTypeChecking(file, false) {
			continue
		}
		wrong = append(wrong, i)
		for _, key := range keys {
			last[i] = last[i] || key&1 != 0
		}
		if doubt[file] {
			l.Early[file.PathKey()] = true
		}
	}
	if len(wrong) == 0 || len(l.Writes) == 0 && len(l.Unknown) == 0 {
		return ""
	}
	var trials []trial
	places := map[*ast.SourceFile][]*ast.Node{}
	for at := range l.Writes {
		file := ast.GetSourceFileOfNode(at)
		places[file] = append(places[file], at)
	}
	g := p.newUses(func(file *ast.SourceFile) bool { return len(places[file]) > 0 })
	// An error can only disappear in the checker responsible for its file.
	// Use Go's assignment, including the weights of the edited files. A change
	// in length alone can put a pair on the same checker for the first time.
	copies := 1
	if changed != nil {
		copies = sharesOf[p.compilerCheckerPool].copies
	}
	var owners map[*ast.SourceFile]int
	if copies > 1 {
		owners = p.goShares(p.files, copies)
	}
	for i, file := range p.files {
		// Nobody checks a file like this again if something that it uses changes.
		unknown := l.Unknown[file.PathKey()] || changed[file] && p.SkipTypeChecking(file, false)
		if len(places[file]) == 0 && !unknown {
			continue
		}
		to, from := g.reached(i), g.users(i)
		first := make([]int, copies)
		for k := range first {
			first[k] = len(from)
		}
		for j, uses := range from {
			if uses && j != i && !p.SkipTypeChecking(p.files[j], false) {
				owner := owners[p.files[j]]
				first[owner] = min(first[owner], j)
			}
		}
		checked := !p.SkipTypeChecking(file, false)
		var near, how []int // files that could lose an error because of this one
		for _, k := range wrong {
			if !to[k] {
				continue
			}
			// What the first file needs from the other one can only change if
			// something between them does. If the first file changed or uses a changed
			// name, the error could come up early now.
			anew := slices.ContainsFunc(moved, func(between int) bool { return to[between] && g.users(k)[between] })
			pair := string(file.PathKey()) + "\x00" + string(p.files[k].PathKey())
			if anew || l.Tried[pair]/manyWays != len(places[file]) {
				delete(l.Tried, pair)
			}
			if unknown {
				return "nobody checks " + string(file.PathKey())
			}
			// A different assignment on a later edit may let another file
			// reach this error first. Keep the possibility even if none
			// of the current owners needs a trial.
			if anew && slices.Contains(moved, i) {
				l.Early[p.files[k].PathKey()] = true
			}
			if !l.Early[p.files[k].PathKey()] {
				continue
			}
			ways := 0
			owner := owners[p.files[k]]
			if checked && i <= k && owner == owners[file] {
				ways = inWhole
			}
			if first[owner] <= k {
				ways |= inText
			}
			if first[owner] < k {
				ways |= atTheEnd
			}
			if ways&^l.Tried[pair] != 0 {
				l.Tried[pair] = l.Tried[pair]%manyWays | ways + len(places[file])*manyWays
				near, how = append(near, k), append(how, ways)
			}
		}
		slices.SortFunc(places[file], func(a, b *ast.Node) int { return a.Pos() - b.Pos() })
		whole := trial{file: i}
		same := map[*ast.Node]int{}
		for _, at := range places[file] {
			var lost []int
			for n, k := range near {
				ways := 0
				if l.Writes[at]&checker.AtOnce != 0 {
					ways = how[n] & (inWhole | inText)
				}
				if l.Writes[at]&checker.AtTheEnd != 0 && last[k] {
					ways |= how[n] & (inWhole | atTheEnd)
				}
				if ways&inWhole != 0 && !slices.Contains(whole.lost, k) {
					whole.lost = append(whole.lost, k)
				}
				if ways&^inWhole != 0 {
					lost = append(lost, k)
				}
			}
			if len(lost) == 0 {
				continue
			}
			// Places in the same declaration or expression share a trial.
			inner := checker.Innermost(at)
			n, ok := same[inner]
			if !ok {
				n = len(trials)
				same[inner] = n
				trials = append(trials, trial{file: i})
			}
			trials[n].at = append(trials[n].at, at)
			for _, k := range lost {
				if !slices.Contains(trials[n].lost, k) {
					trials[n].lost = append(trials[n].lost, k)
				}
			}
		}
		if len(whole.lost) > 0 {
			trials = append(trials, whole)
		}
	}
	if len(trials) > mostTrials {
		return "too many places to try"
	}
	for i, goesWrong := range p.try(trials) {
		if goesWrong {
			return "an error could get lost because of " + string(p.files[trials[i].file].PathKey())
		}
	}
	return ""
}

// Keep at most this many independent checkers running at once.
const mostTries = 16

type trialJob struct {
	index int
	nodes []*ast.Node // nil for a whole file
}

// try checks a whole file once. A declaration needs two answers: can an
// error come up at all, and does the checker lose it at any start? Either
// negative answer settles the question. With room for all the starts, try
// them together and usually avoid a second round. Otherwise use the first
// question to rule out starts before giving them to copies.
func (p *Program) try(trials []trial) []bool {
	out := make([]bool, len(trials))
	if len(trials) == 0 {
		return out
	}
	checked := make(map[*ast.SourceFile]int, len(p.files))
	for _, file := range p.files {
		if !p.SkipTypeChecking(file, false) {
			checked[file] = 0
		}
	}
	limit := min(mostTries, max(processors(), manyCopies))
	starts := make([][][]*ast.Node, len(trials))
	count := 0
	for i, one := range trials {
		if one.at == nil {
			count++
		} else {
			starts[i] = checker.Starts(one.at)
			count += len(starts[i])
		}
	}
	quick := count > limit
	for pass := 0; pass < 2; pass++ {
		var jobs []trialJob
		for i, list := range starts {
			if pass == 1 && !out[i] {
				continue
			}
			if list == nil {
				jobs = append(jobs, trialJob{i, nil})
			} else if quick {
				jobs = append(jobs, trialJob{i, list[0]})
			} else {
				for _, nodes := range list {
					jobs = append(jobs, trialJob{i, nodes})
				}
			}
		}
		if len(jobs) == 0 {
			return out
		}
		clear(out)
		var all [][][]*ast.Node
		if quick {
			all = starts
		}
		if !p.runTrials(trials, checked, jobs, all, out, limit) {
			out[0] = true // A failed copy needs an ordinary check.
			return out
		}
		for i, yes := range out {
			if yes && starts[i] == nil {
				// Other results may still need their second pass. Report
				// the whole file that actually lost an error.
				clear(out)
				out[i] = true
				return out
			}
		}
		quick = !quick
	}
	return out
}

// runTrials shares the first step when two places start in the very same
// declaration. An outer function's result type can take more work than all
// the remaining steps combined. A nil starts selects the exact pass.
func (p *Program) runTrials(trials []trial, checked map[*ast.SourceFile]int, jobs []trialJob, starts [][][]*ast.Node, found []bool, limit int) bool {
	var groups [][]trialJob
	byStart := map[*ast.Node]int{}
	for _, job := range jobs {
		if job.nodes == nil {
			groups = append(groups, []trialJob{job})
			continue
		}
		first := job.nodes[0]
		group, ok := byStart[first]
		if !ok {
			group = len(groups)
			byStart[first] = group
			groups = append(groups, nil)
		}
		groups[group] = append(groups[group], job)
	}
	finish := func(c *checker.Checker, job trialJob) bool {
		one := trials[job.index]
		var files map[*ast.SourceFile]bool
		if job.nodes == nil {
			files = c.Alone(context.TODO(), p.files[one.file], checked)
		} else if starts != nil {
			files = c.ComesUp(starts[job.index], one.at)
		} else {
			files = c.BringUp(job.nodes[1:])
		}
		return slices.ContainsFunc(one.lost, func(k int) bool { return files[p.files[k]] })
	}
	n := min(limit, len(groups))
	replies, ok := slop.Copies(n, func(k int) string {
		w := &ast.ReplyWriter{}
		for at := k; at < len(groups); at += n {
			group := groups[at]
			job := group[0]
			c, _ := checker.NewChecker(p, nil)
			if job.nodes != nil {
				c.StartTrial(job.nodes[0], checked, starts != nil)
			}
			if len(group) == 1 {
				if finish(c, job) {
					w.Int(job.index + 1)
				}
				continue
			}
			for len(group) > 0 {
				batch := group[:min(len(group), limit/n)]
				parts, ok := slop.Copies(len(batch), func(j int) string {
					if finish(c, batch[j]) {
						return "yes"
					}
					return ""
				})
				if !ok {
					return ""
				}
				for j, part := range parts {
					if part != "" {
						w.Int(batch[j].index + 1)
					}
				}
				group = group[len(batch):]
			}
		}
		w.Int(0)
		return string(w.Bytes)
	})
	if !ok {
		return false
	}
	for _, reply := range replies {
		if reply == "" {
			return false
		}
		r := &ast.ReplyReader{Reply: reply}
		for i := r.Int(); i > 0; i = r.Int() {
			found[i-1] = true
		}
	}
	return true
}

// uses knows which files can need something from which others. Every file can use
// what is global.
type uses struct {
	place    map[*ast.SourceFile]int
	to, from [][]int
	global   []int
	seen     [2]map[int][]bool
}

// newUses leaves out declaration files that nobody checks, unless writes says that
// a type was written there. They can be global without an import.
func (p *Program) newUses(writes func(*ast.SourceFile) bool) *uses {
	g := &uses{place: make(map[*ast.SourceFile]int, len(p.files)), to: make([][]int, len(p.files)), from: make([][]int, len(p.files)), seen: [2]map[int][]bool{{}, {}}}
	for i, file := range p.files {
		g.place[file] = i
	}
	for i, file := range p.files {
		if len(file.ModuleAugmentations) > 0 || len(file.GlobalExports) > 0 || !ast.IsExternalModule(file) && (!file.IsDeclarationFile || len(file.Imports()) > 0 || writes(file) || !p.SkipTypeChecking(file, false) && !p.IsSourceFileDefaultLibrary(file.PathKey())) {
			g.global = append(g.global, i)
		}
		for _, resolved := range p.resolvedModules[file.PathKey()] {
			if resolved != nil && resolved.IsResolved() {
				if to := p.GetSourceFileForResolvedModule(resolved); to != nil && to != file {
					g.to[i] = append(g.to[i], g.place[to])
					g.from[g.place[to]] = append(g.from[g.place[to]], i)
				}
			}
		}
	}
	return g
}

func walk(start []int, next [][]int, seen []bool) []bool {
	for len(start) > 0 {
		at := start[len(start)-1]
		start = start[:len(start)-1]
		if !seen[at] {
			seen[at] = true
			start = append(start, next[at]...)
		}
	}
	return seen
}

// reached has the files that a type in this one can come from, and this one.
func (g *uses) reached(at int) []bool {
	if g.seen[0][at] == nil {
		g.seen[0][at] = walk(append([]int{at}, g.global...), g.to, make([]bool, len(g.to)))
	}
	return g.seen[0][at]
}

// users has the files that can use a type from this one, and this one.
func (g *uses) users(at int) []bool {
	if g.seen[1][at] == nil {
		g.seen[1][at] = walk([]int{at}, g.from, make([]bool, len(g.to)))
		if slices.ContainsFunc(g.global, func(i int) bool { return g.seen[1][at][i] }) {
			for i := range g.to {
				g.seen[1][at][i] = true
			}
		}
	}
	return g.seen[1][at]
}
