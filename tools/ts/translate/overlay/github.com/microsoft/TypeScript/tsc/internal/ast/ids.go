package ast

import (
	"sync/atomic"

	"slop"
)

// While copies of the program load files together, both kinds of ids come from
// words that they share. An id can end up in a name, so no two may be the same.
var sharedIds []int

// ShareIds makes ids go on in shared memory. The caller has to be the one that
// all copies start from.
func ShareIds() {
	sharedIds = []int{int(nextNodeId.Load()), int(nextSymbolId.Load())}
}

// KeepIds goes back to counting alone, after what the copies used if they did
// well.
func KeepIds(ok bool) {
	if ok {
		nextNodeId.Store(uint64(sharedIds[0]))
		nextSymbolId.Store(uint64(sharedIds[1]))
	}
	sharedIds = nil
}

func nextId(own *atomic.Uint64, kind int) uint64 {
	if sharedIds != nil {
		return uint64(slop.Add(&sharedIds[kind], 1)) + 1
	}
	return own.Add(1)
}

func GetNodeId(node *Node) NodeId {
	id := node.id.Load()
	if id == 0 {
		id = nextId(&nextNodeId, 0)
		node.id.Store(id)
	}
	return NodeId(id)
}

func GetSymbolId(symbol *Symbol) SymbolId {
	id := symbol.id.Load()
	if id == 0 {
		id = nextId(&nextSymbolId, 1)
		symbol.id.Store(id)
	}
	return SymbolId(id)
}
