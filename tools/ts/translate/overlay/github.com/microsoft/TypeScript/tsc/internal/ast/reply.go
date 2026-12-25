package ast

import (
	"unsafe"

	"github.com/microsoft/TypeScript/tsc/internal/core"
	"github.com/microsoft/TypeScript/tsc/internal/diagnostics"
)

// A reply holds diagnostics as numbers and strings. A file is its place in the
// program, counted from 1.

type ReplyWriter struct {
	Bytes []byte
	Files map[*SourceFile]int
}

func (w *ReplyWriter) Int(n int) {
	u := uint(n)<<1 ^ uint(n>>63)
	for u > 127 {
		w.Bytes = append(w.Bytes, byte(u)|128)
		u >>= 7
	}
	w.Bytes = append(w.Bytes, byte(u))
}

func (w *ReplyWriter) Text(s string) {
	w.Int(len(s))
	w.Bytes = append(w.Bytes, s...)
}

// Node sends the address of a node in a syntax tree. Trees are complete before
// the program is copied, so every copy has them at the same addresses.
func (w *ReplyWriter) Node(n *Node) { w.Int(int(uintptr(unsafe.Pointer(n)))) }

func (w *ReplyWriter) Ints(list []int) {
	w.Int(len(list))
	for _, n := range list {
		w.Int(n)
	}
}

func (w *ReplyWriter) flag(b bool) {
	if b {
		w.Int(1)
	} else {
		w.Int(0)
	}
}

func (w *ReplyWriter) Diagnostics(list []*Diagnostic) {
	w.Int(len(list))
	for _, d := range list {
		file := 0
		if d.file != nil {
			file = w.Files[d.file]
			if file == 0 {
				panic("a diagnostic for a file outside the program")
			}
		}
		w.Int(file)
		w.Int(d.loc.Pos())
		w.Int(d.loc.End())
		w.Int(int(d.code))
		w.Int(int(d.category))
		w.Text(d.source)
		w.Text(d.messageText)
		w.Text(string(d.messageKey))
		w.flag(d.message != nil && d.messageKey == "")
		if d.message != nil && d.messageKey == "" {
			w.Text(d.message.String())
		}
		w.Int(len(d.messageArgs))
		for _, a := range d.messageArgs {
			w.Text(a)
		}
		w.Diagnostics(d.messageChain)
		w.Diagnostics(d.relatedInformation)
		w.flag(d.reportsUnnecessary)
		w.flag(d.reportsDeprecated)
		w.flag(d.skippedOnNoEmit)
		w.flag(d.repopulateInfo != nil)
		if r := d.repopulateInfo; r != nil {
			w.Int(int(r.Kind))
			w.Text(r.ModuleReference)
			w.Int(int(r.Mode))
			w.Text(r.PackageName)
		}
	}
}

// Each text that the program cuts out is stored, so the reader keeps its place
// in the whole reply instead of cutting off what it has read.
type ReplyReader struct {
	Reply string
	At    int
	Files []*SourceFile
}

func (r *ReplyReader) Int() int {
	u, shift := uint(0), 0
	for ; r.Reply[r.At] > 127; r.At++ {
		u |= uint(r.Reply[r.At]&127) << shift
		shift += 7
	}
	u |= uint(r.Reply[r.At]) << shift
	r.At++
	return int(u>>1) ^ -int(u&1)
}

func (r *ReplyReader) Ints() []int {
	list := make([]int, r.Int())
	for i := range list {
		list[i] = r.Int()
	}
	return list
}

func (r *ReplyReader) Text() string {
	n := r.Int()
	r.At += n
	return r.Reply[r.At-n : r.At]
}

// Node returns nil for a zero.
func (r *ReplyReader) Node() *Node { return (*Node)(unsafe.Pointer(uintptr(r.Int()))) }

func (r *ReplyReader) Diagnostics() []*Diagnostic {
	n := r.Int()
	if n == 0 {
		return nil
	}
	list := make([]*Diagnostic, n)
	for i := range list {
		d := &Diagnostic{}
		if file := r.Int(); file > 0 {
			d.file = r.Files[file-1]
		}
		pos := r.Int()
		d.loc = core.NewTextRange(pos, r.Int())
		d.code = int32(r.Int())
		d.category = diagnostics.Category(r.Int())
		d.source = r.Text()
		d.messageText = r.Text()
		d.messageKey = diagnostics.Key(r.Text())
		if r.Int() > 0 {
			d.message = diagnostics.NewAdHocMessage(r.Text())
		}
		if n := r.Int(); n > 0 {
			d.messageArgs = make([]string, n)
			for k := range d.messageArgs {
				d.messageArgs[k] = r.Text()
			}
		}
		d.messageChain = r.Diagnostics()
		d.relatedInformation = r.Diagnostics()
		d.reportsUnnecessary = r.Int() > 0
		d.reportsDeprecated = r.Int() > 0
		d.skippedOnNoEmit = r.Int() > 0
		if r.Int() > 0 {
			info := &RepopulateDiagnosticInfo{}
			info.Kind = RepopulateDiagnosticKind(r.Int())
			info.ModuleReference = r.Text()
			info.Mode = core.ResolutionMode(r.Int())
			info.PackageName = r.Text()
			d.repopulateInfo = info
		}
		list[i] = d
	}
	return list
}
