package errors

import "slop"

type errorString struct{ s string }

func (e *errorString) Error() string { return e.s }

func New(text string) error { return &errorString{text} }

func Unwrap(err error) error {
	u, ok := err.(interface{ Unwrap() error })
	if !ok {
		return nil
	}
	return u.Unwrap()
}

func Is(err, target error) bool {
	if err == nil || target == nil {
		return err == target
	}
	return is(err, target, slop.Comparable(target))
}

func is(err, target error, comparable bool) bool {
	for err != nil {
		if comparable && err == target {
			return true
		}
		if x, ok := err.(interface{ Is(error) bool }); ok && x.Is(target) {
			return true
		}
		if j, ok := err.(interface{ Unwrap() []error }); ok {
			for _, x := range j.Unwrap() {
				if is(x, target, comparable) {
					return true
				}
			}
			break
		}
		err = Unwrap(err)
	}
	return false
}

type joinError struct{ errs []error }

func (e *joinError) Unwrap() []error { return e.errs }

func (e *joinError) Error() string {
	s := ""
	for i, err := range e.errs {
		if i > 0 {
			s += "\n"
		}
		s += err.Error()
	}
	return s
}

func Join(errs ...error) error {
	e := &joinError{}
	for _, err := range errs {
		if err != nil {
			e.errs = append(e.errs, err)
		}
	}
	if len(e.errs) == 0 {
		return nil
	}
	return e
}

var ErrUnsupported = New("unsupported operation")

func As(err error, target any) bool {
	if err == nil {
		return false
	}
	if target == nil {
		panic("errors: target cannot be nil")
	}
	if slop.GoKind(slop.TypeID(target)) != 22 || slop.Word(target) == 0 { // reflect.Pointer
		panic("errors: target must be a non-nil pointer")
	}
	if put(target, nil) < 0 {
		panic("errors: *target must be interface or implement error")
	}
	return as(err, target)
}

// put stores err in target and returns 1, or returns 0 if err doesn't fit there.
// A target that Go doesn't allow gives -1.
//
//slop:put_error(target,err)
func put(target any, err error) int

func as(err error, target any) bool {
	for err != nil {
		if put(target, err) == 1 {
			return true
		}
		if x, ok := err.(interface{ As(any) bool }); ok && x.As(target) {
			return true
		}
		if j, ok := err.(interface{ Unwrap() []error }); ok {
			for _, x := range j.Unwrap() {
				if as(x, target) {
					return true
				}
			}
			break
		}
		err = Unwrap(err)
	}
	return false
}

// asType does the same for a type that is known during the translation.
func asType[E error](err error, target *E) bool {
	for err != nil {
		if e, ok := err.(E); ok {
			*target = e
			return true
		}
		if x, ok := err.(interface{ As(any) bool }); ok && x.As(target) {
			return true
		}
		if j, ok := err.(interface{ Unwrap() []error }); ok {
			for _, x := range j.Unwrap() {
				if asType(x, target) {
					return true
				}
			}
			break
		}
		err = Unwrap(err)
	}
	return false
}

func AsType[E error](err error) (E, bool) {
	var e, none E
	if asType(err, &e) {
		return e, true
	}
	return none, false // An As method can change e and still say no.
}
