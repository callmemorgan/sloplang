package fmt

import (
	"reflect"
	"slop"
)

// These methods replace the ones that need the reflect package. The rest of
// this package is Go's own code.

func (p *pp) printArg(arg any, verb rune) {
	switch {
	case arg == nil && verb != 'T' && verb != 'v':
		p.badVerb(arg, reflect.Value{}, verb)
	case arg == nil:
		p.fmt.padString(nilAngleString)
	case verb == 'T':
		p.fmt.fmtS(slop.TypeName(arg))
	default:
		v, ok := arg.(reflect.Value) // It prints as what it holds.
		if !ok {
			v = reflect.ValueOf(arg)
		}
		if verb == 'p' && v.Kind() == reflect.Pointer && v.IsNil() {
			p.fmtPointer(arg, v, verb) // Go does this before it looks for methods.
			return
		}
		p.printValue(v, verb, 0)
	}
}

// printValue only names the type of a value that it can't look into.
func (p *pp) printValue(v reflect.Value, verb rune, depth int) {
	arg := v.Interface()
	if arg == nil && depth == 0 {
		p.buf.writeString(invReflectString)
		return
	} else if arg == nil && p.fmt.sharpV {
		p.buf.writeString("interface {}(nil)")
		return
	} else if arg == nil {
		p.buf.writeString(nilAngleString)
		return
	}
	if v.Kind() == reflect.Pointer && v.IsNil() && !p.erroring && p.borrowed(arg, verb) {
		// In Go the method panics, and catchPanic prints this.
		p.buf.writeString(nilAngleString)
		return
	}
	if p.handleMethods(arg, v, verb) {
		return
	}
	switch x := slop.Plain(arg).(type) {
	case []byte:
		switch verb {
		case 'v', 'd', 's', 'q', 'x', 'X':
			name := slop.TypeName(arg)
			if depth == 0 && name == "[]uint8" {
				name = "[]byte"
			}
			p.fmtBytes(x, verb, name)
		default:
			p.printList(arg, verb, len(x), func(i int) any { return x[i] })
		}
		return
	case []string:
		p.printList(arg, verb, len(x), func(i int) any { return x[i] })
		return
	case []int:
		p.printList(arg, verb, len(x), func(i int) any { return x[i] })
		return
	case []any:
		p.printList(arg, verb, len(x), func(i int) any { return x[i] })
		return
	}
	switch slop.Kind(arg) {
	case 1:
		p.fmtBool(arg, v, slop.Word(arg) != 0, verb)
	case 2:
		p.fmtInteger(arg, v, uint64(slop.Word(arg)), signed, verb)
	case 3:
		p.fmtInteger(arg, v, uint64(slop.Word(arg)), unsigned, verb)
	case 4:
		size := 64
		if v.Kind() == reflect.Float32 {
			size = 32
		}
		p.fmtFloat(arg, v, slop.Real(arg), size, verb)
	case 5:
		p.fmtString(arg, v, slop.Text(arg), verb)
	default:
		if v.Kind() == reflect.Pointer && v.IsNil() {
			p.fmtPointer(arg, v, verb)
			return
		}
		p.buf.writeByte('?')
		p.buf.writeString(slop.TypeName(arg))
	}
}

// borrowed says whether handleMethods would call a method that needs the value
// behind a pointer.
func (p *pp) borrowed(arg any, verb rune) bool {
	_, isError := arg.(error)
	if verb == 'w' {
		if !isError || !p.wrapErrs {
			return false // It's the wrong verb here.
		}
		verb = 'v'
	}
	if _, ok := arg.(Formatter); ok {
		return slop.Borrows(arg, "Format")
	} else if p.fmt.sharpV {
		_, ok := arg.(GoStringer)
		return ok && slop.Borrows(arg, "GoString")
	}
	switch verb {
	case 'v', 's', 'x', 'X', 'q':
		if isError {
			return slop.Borrows(arg, "Error")
		}
		_, ok := arg.(Stringer)
		return ok && slop.Borrows(arg, "String")
	}
	return false
}

func (p *pp) printList(list any, verb rune, n int, at func(int) any) {
	open, between, end := "[", " ", "]"
	if p.fmt.sharpV {
		open, between, end = slop.TypeName(list)+"{", ", ", "}"
		if slop.First(list) == 0 {
			open, end = slop.TypeName(list), nilParenString
		}
	}
	p.buf.writeString(open)
	for i := range n {
		if i > 0 {
			p.buf.writeString(between)
		}
		p.printValue(reflect.ValueOf(at(i)), verb, 1)
	}
	p.buf.writeString(end)
}
