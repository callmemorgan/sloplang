package slop

var part func(int)

func share(i uint) string {
	ownPart()
	done := false
	defer func() {
		if !done {
			stop() // A panic. The other copies could wait for this one forever.
		}
	}()
	part(int(i))
	done = true
	return ""
}

//slop:trap("a copy has panicked")
func stop()

// openHeap is 0 if copies can't share memory here, or little memory is left.
//
//slop:open_heap()
func openHeap() uint

//slop:own_part()
func ownPart()

//slop:{
//slop:  let ok=run_copies(usize(n),buffer(),words(0),self,@share)
//slop:  close_heap(saved,ok)
//slop:  return ok
//slop:}
func runShared(n int, saved uint) bool

// Share runs f for each number below n, each time in a copy of the program, as
// Copies does. But everything that the copies allocate is shared: each of them
// can use what another has made, and the caller finds it all in place at the
// end. What a copy changes in older memory still stays in the copy. A copy must
// not change a map that another one made while it loops over that map.
//
// prepare runs first, in the program itself, and what it allocates is shared as
// well. The copies need a place there to exchange values with Add and Claim. A
// value that one of them stores before such a call is there for each copy that
// sees the result of the call.
//
// If any copy fails, or this system can't share memory, the result is false and
// everything that was allocated since is gone. So nothing older may point to what
// prepare makes, apart from variables that the caller sets again.
//
// Only the program itself can share. A copy that calls this ends at once.
func Share(n int, prepare func(), f func(int)) bool {
	saved := openHeap()
	if saved == 0 {
		return false
	}
	prepare()
	part = f
	ok := runShared(n, saved)
	part = nil
	return ok
}

// Add adds n to a number that copies share, and gives what it was before.
//
//slop:word_int(heap_add(self.h,p,int_word(n)))
func Add(p *int, n int) int

// Claim changes a number that copies share from 0 to n. It says false if another
// copy was first.
//
//slop:heap_swap(self.h,p,0,int_word(n))
func Claim(p *int, n int) bool

// Wait gives a number that copies share as soon as it is not what it was. After
// a tenth of a second it gives the same number again.
//
//slop:word_int(heap_wait(self.h,p,int_word(was)))
func Wait(p *int, was int) int

// TextID is a small number that all copies have for the same text, and no other.
//
//slop:text_id(s)
func TextID(s string) uint
