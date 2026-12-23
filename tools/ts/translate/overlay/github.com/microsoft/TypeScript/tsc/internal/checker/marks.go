package checker

import "github.com/microsoft/TypeScript/tsc/internal/ast"

// Checking a file marks the imports and other aliases that its code uses, and
// the JavaScript writer keeps only those. A copy of the program lists what it
// marks so that the parent can mark the same.
type AliasMarks struct {
	on   bool
	list []*ast.Node
}

var marks AliasMarks

// StartAliasMarks begins a list of the aliases that are marked from now on.
func StartAliasMarks() { marks = AliasMarks{on: true} }

// TakeAliasMarks returns that list as declarations.
func TakeAliasMarks() []*ast.Node { return marks.list }

func (c *Checker) MarkAliasDeclaration(node *ast.Node) {
	if symbol := c.getSymbolOfDeclaration(node); symbol != nil {
		c.aliasSymbolLinks.Get(symbol).referenced = true
	}
}

func (c *Checker) markAliasSymbolAsReferenced(symbol *ast.Symbol) {
	links := c.aliasSymbolLinks.Get(symbol)
	if !links.referenced {
		links.referenced = true
		node := c.getDeclarationOfAliasSymbol(symbol)
		if node == nil {
			panic("Unexpected nil in markAliasSymbolAsReferenced")
		}
		if marks.on {
			marks.list = append(marks.list, node)
		}
		if ast.IsImportEqualsDeclaration(node) && node.AsImportEqualsDeclaration().ModuleReference.Kind != ast.KindExternalModuleReference {
			if c.getSymbolFlags(c.resolveSymbol(symbol))&ast.SymbolFlagsValue != 0 {
				left := ast.GetFirstIdentifier(node.AsImportEqualsDeclaration().ModuleReference)
				c.markIdentifierAliasReferenced(left)
			}
		}
	}
}
