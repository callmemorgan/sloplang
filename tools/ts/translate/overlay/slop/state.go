package slop

// A program can save its heap for the next run. bootstrap/saved_state.h looks
// after the files. The program keeps a list of what it asked the disk, because
// a saved answer holds only while the disk gives the same replies.

// Wanted says whether the user asked for a saved state.
//
//slop:state_wanted()
func Wanted() bool

// Out has everything the program printed so far, for Save to print.
var Out []byte

// Asking turns the list on. Source marks the bytes of source files, which may
// change, and Globbing marks folders that a glob in the settings looks through.
var Asking, Source, Globbing bool

// Asked has each question in the form that saved_state.h describes.
var Asked []byte

func Ask(kind byte, path, answer string) {
	if Asking {
		Asked = append(Asked, kind,
			byte(len(path)), byte(len(path)>>8), byte(len(path)>>16), byte(len(path)>>24),
			byte(len(answer)), byte(len(answer)>>8), byte(len(answer)>>16), byte(len(answer)>>24))
		Asked = append(Asked, path...)
		Asked = append(Asked, answer...)
	}
}

// Hash gives sixteen bytes that stand for a text.
//
//slop:text_of(text_id(state_hash(s)))
func Hash(s string) string

// Changes lists what is different in a resumed program: 's' and the path of a
// source file, or 'g' and a folder, each ending in a zero byte.
//
//slop:text_of(text_id(state_changes()))
func Changes() string

// Restart begins an ordinary run in place of a resumed one.
//
//slop:state_restart()
func Restart()

//slop:{
//slop:  let mut done=false
//slop:  scratch {
//slop:    let questions=buffer()
//slop:    push_slice(questions,asked)
//slop:    let output=buffer()
//slop:    push_slice(output,printed)
//slop:    done=state_save(self.h,self.names,buf_take_bytes(questions),keep,buf_take_bytes(output),usize(code))
//slop:  }
//slop:  done
//slop:}
func save(asked []byte, keep bool, printed []byte, code int) bool

// Save prints Out and then saves the heap. With keep, the answers that the last
// run depended on count for this one too.
func Save(asked []byte, keep bool, code int) bool {
	out := Out
	Out = nil
	return save(asked, keep, out, code)
}
