package compiler

import (
	"math/bits"
	"slices"

	"github.com/microsoft/TypeScript/tsc/internal/ast"
	"github.com/microsoft/TypeScript/tsc/internal/core"
)

// Go gives each checker about the same amount of source text, and mostly files
// that import each other. That works well unless one file near the top of a large
// project needs the types of most of it. Then each copy that has a file leading
// there, such as a test, works out all of those types again.
//
// So there is a second way to share out the files. The cost of a file is its own
// check plus the size of everything that it can reach and its copy hasn't
// reached yet. The files that reach the most go first. Each goes to the copy
// where it adds the least, as long as no copy gets more than a limit. The limit
// is about as low as it can be.

type shareGraph struct {
	check []int   // the weight of checking each file when its imports are known
	size  []int   // the weight of working out what others need from it
	needs [][]int // the files that each file imports
	// Files that import each other in a circle reach the same files.
	group   []int
	reached [][]uint64 // for each group, one bit for each file

	reach []int // the size of all that a group reaches
	order []int // the files that reach the most first
	weigh bitWeights

	index, low []int
	stack      []int
	count      int
}

// These come from counting instructions for each file of two large projects, a
// server and a web app. Checking JSX takes about twice as long as other code,
// and an import adds about as much as 25 nodes. What others need from a file
// took between 0.3 and 0.9 times as long as checking it, so call it half.
const (
	shareCheckWeight  = 2
	shareJsxWeight    = 4
	shareImportWeight = 50
	shareTries        = 8
	// Eight copies don't start for less than this.
	shareLeast = 80000
	// The estimate leaves out what every copy has to work out anyway, like the
	// types of a library that all files use. A small gain could be a loss.
	shareGain = 1000000
	// Beyond this, planning would take longer than it saves.
	shareFiles = 5000
)

// wideShares gives the copy of each file that needs checking for manyCopies. It
// is nil for a small project.
func (p *Program) wideShares(files []*ast.SourceFile) map[*ast.SourceFile]int {
	total := 0
	for _, file := range files {
		total += shareCheck(file)
	}
	if len(files) < manyCopies || total < shareLeast {
		return nil
	}
	usual := p.goShares(files, manyCopies)
	if len(files) > shareFiles {
		return usual
	}
	g := p.newShareGraph(files)
	theirs := make([]int, len(files))
	for i, file := range files {
		theirs[i] = usual[file]
	}
	mine := g.plan(manyCopies)
	if g.slowest(theirs)-g.slowest(mine) < shareGain {
		return usual
	}
	owners := make(map[*ast.SourceFile]int, len(files))
	for i, file := range files {
		owners[file] = mine[i]
	}
	return owners
}

func shareCheck(file *ast.SourceFile) int {
	weight := shareCheckWeight
	if file.ScriptKind == core.ScriptKindTSX || file.ScriptKind == core.ScriptKindJSX {
		weight = shareJsxWeight
	}
	return weight*getCheckerAssociationBaseWeight(file.NodeCount, len(file.Text())) + shareImportWeight*len(file.Imports())
}

func (p *Program) newShareGraph(files []*ast.SourceFile) *shareGraph {
	numbers := make(map[*ast.SourceFile]int, len(files))
	for i, file := range files {
		numbers[file] = i
	}
	g := &shareGraph{
		check: make([]int, len(files)),
		size:  make([]int, len(files)),
		needs: make([][]int, len(files)),
		group: make([]int, len(files)),
		index: make([]int, len(files)),
		low:   make([]int, len(files)),
		order: make([]int, len(files)),
	}
	for i, file := range files {
		g.order[i] = i
		g.size[i] = getCheckerAssociationBaseWeight(file.NodeCount, len(file.Text()))
		g.check[i] = shareCheck(file)
		for _, resolved := range p.resolvedModules[file.PathKey()] {
			if resolved != nil && resolved.IsResolved() {
				if to, ok := numbers[p.GetSourceFileForResolvedModule(resolved)]; ok && to != i {
					g.needs[i] = append(g.needs[i], to)
				}
			}
		}
	}
	for i := range files {
		if g.index[i] == 0 {
			g.visit(i)
		}
	}
	g.weigh = newBitWeights(g.size)
	g.reach = make([]int, len(g.reached))
	for k, set := range g.reached {
		g.reach[k] = g.weigh.of(set)
	}
	slices.SortFunc(g.order, func(a, b int) int {
		if x, y := g.reach[g.group[a]], g.reach[g.group[b]]; x != y {
			return y - x
		}
		return a - b
	})
	return g
}

// plan divides the files among n copies.
func (g *shareGraph) plan(n int) []int {
	total := 0
	for _, check := range g.check {
		total += check
	}
	// One copy can hold everything within the highest limit. Each try halves the
	// range that the lowest one is in.
	low := max(g.reach[g.group[g.order[0]]], total/n)
	for _, size := range g.size {
		total += size
	}
	high := total
	best := g.place(n, high)
	for range shareTries {
		middle := (low + high) / 2
		if found := g.place(n, middle); found != nil {
			best, high = found, middle
		} else {
			low = middle
		}
	}
	return best
}

// slowest estimates the cost of the copy that has the most to do.
func (g *shareGraph) slowest(owners []int) int {
	loads := make([]int, manyCopies)
	have := make([][]uint64, manyCopies)
	for c := range have {
		have[c] = make([]uint64, (len(g.size)+63)/64)
	}
	for _, i := range g.order {
		c := owners[i]
		loads[c] += g.check[i] + g.weigh.add(g.reached[g.group[i]], have[c])
	}
	return slices.Max(loads)
}

// visit finds the groups with Tarjan's algorithm. A group is complete before
// any group that needs it, so its files are known by then.
func (g *shareGraph) visit(i int) {
	g.count++
	g.index[i], g.low[i] = g.count, g.count
	g.group[i] = -1
	g.stack = append(g.stack, i)
	for _, to := range g.needs[i] {
		if g.index[to] == 0 {
			g.visit(to)
			g.low[i] = min(g.low[i], g.low[to])
		} else if g.group[to] < 0 {
			g.low[i] = min(g.low[i], g.index[to])
		}
	}
	if g.low[i] != g.index[i] {
		return
	}
	set := make([]uint64, (len(g.size)+63)/64)
	start := len(g.stack) - 1
	for g.stack[start] != i {
		start--
	}
	for _, member := range g.stack[start:] {
		g.group[member] = len(g.reached)
		set[member/64] |= 1 << (member % 64)
	}
	for _, member := range g.stack[start:] {
		for _, to := range g.needs[member] {
			// Skip what an earlier import has already added.
			if set[to/64]>>(to%64)&1 == 0 {
				for k, word := range g.reached[g.group[to]] {
					set[k] |= word
				}
			}
		}
	}
	g.stack = g.stack[:start]
	g.reached = append(g.reached, set)
}

// place returns the copy of each file, or nil if a copy would exceed the limit.
func (g *shareGraph) place(n, limit int) []int {
	loads := make([]int, n)
	have := make([][]uint64, n)
	for c := range have {
		have[c] = make([]uint64, (len(g.size)+63)/64)
	}
	owners := make([]int, len(g.size))
	for _, i := range g.order {
		set := g.reached[g.group[i]]
		best, least := -1, 0
		for c, load := range loads {
			if load > 0 || c == 0 || loads[c-1] > 0 { // Empty copies are all the same.
				adds := g.check[i] + g.weigh.missing(set, have[c])
				if load+adds <= limit && (best < 0 || adds < least || adds == least && load < loads[best]) {
					best, least = c, adds
				}
			}
		}
		if best < 0 {
			return nil
		}
		owners[i] = best
		loads[best] += least
		g.weigh.add(set, have[best])
	}
	return owners
}

// bitWeights adds up the sizes of the files in a set, eight files at a time.
type bitWeights []int

func newBitWeights(sizes []int) bitWeights {
	w := make(bitWeights, (len(sizes)+63)/64*8*256)
	for start := 0; start < len(sizes); start += 8 {
		table := w[start*32 : start*32+256]
		for b := 1; b < 256; b++ {
			if i := start + bits.TrailingZeros8(uint8(b)); i < len(sizes) {
				table[b] = table[b&(b-1)] + sizes[i]
			}
		}
	}
	return w
}

func (w bitWeights) of(set []uint64) int { return w.missing(set, nil) }

// add puts one set into the other and gives the weight of what is new.
func (w bitWeights) add(set, into []uint64) int {
	sum := w.missing(set, into)
	for k, word := range set {
		into[k] |= word
	}
	return sum
}

// missing weighs what is in a set but not in the other.
func (w bitWeights) missing(set, other []uint64) (sum int) {
	for k, word := range set {
		if other != nil {
			word &^= other[k]
		}
		for at := k * 8 * 256; word != 0; at += 256 {
			sum += w[at+int(word&255)]
			word >>= 8
		}
	}
	return sum
}
