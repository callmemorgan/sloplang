package slop

var job func(int) string

func work(i uint) string { return job(int(i)) }

//slop:{
//slop:  let replies=buffer()
//slop:  let ends=words(0)
//slop:  if !run_copies(usize(into.len),replies,ends,self,@work) { return false }
//slop:  let all=buf_bytes(replies)
//slop:  let mut at=0
//slop:  for i in 0..word_len(ends) {
//slop:    word_set(self.h,into.at+i,text_id(all[at..word_get(ends,i)]))
//slop:    at=word_get(ends,i)
//slop:  }
//slop:  return true
//slop:}
func run(into []string) bool

// Copies runs f for each number below n, each time in a copy of the program,
// and gives the replies in order. What f changes stays in its copy. If any copy
// fails, for example because f panics or prints, the result is false.
func Copies(n int, f func(int) string) ([]string, bool) {
	out := make([]string, n)
	job = f
	ok := run(out)
	job = nil
	return out, ok
}
