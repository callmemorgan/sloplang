package os

import (
	"io/fs"
	"time"
)

var Args []string = args()

func args() []string {
	out := []string{"program"}
	for i := 0; i < argCount(); i++ {
		out = append(out, argAt(i))
	}
	return out
}

//slop:isize(argc())
func argCount() int

//slop:arg(usize(i))
func argAt(i int) string

type File struct{ fd int }

var Stdout = &File{1}
var Stderr = &File{2}

//slop:print_bytes(s)
func writeOut(s string)

//slop:err_bytes(s)
func writeErr(s string)

func (f *File) WriteString(s string) (int, error) {
	if f.fd == 1 {
		writeOut(s)
	} else {
		writeErr(s)
	}
	return len(s), nil
}

func (f *File) Write(b []byte) (int, error) { return f.WriteString(string(b)) }

var ErrNotExist = fs.ErrNotExist

type missing struct{}

func (missing) Error() string        { return "no such file or directory" }
func (missing) Is(target error) bool { return target == ErrNotExist }

//slop:read_all(name)
func readAll(name string) string

//slop:isize(word_get(self.h,40))
func readError() int

func ReadFile(name string) ([]byte, error) {
	s := readAll(name)
	if readError() != 0 {
		return nil, &PathError{Op: "open", Path: name, Err: missing{}}
	}
	return []byte(s), nil
}

type (
	PathError = fs.PathError
	FileInfo  = fs.FileInfo
	FileMode  = fs.FileMode
	DirEntry  = fs.DirEntry
)

type fileStat struct {
	name string
	mode int
	size int64
	when int64
	nano int64
}

func (s *fileStat) Name() string { return s.name }
func (s *fileStat) Size() int64  { return s.size }
func (s *fileStat) Mode() fs.FileMode {
	m := fs.FileMode(s.mode & 0o777)
	if s.IsDir() {
		m |= fs.ModeDir
	}
	return m
}
func (s *fileStat) ModTime() time.Time { return time.Unix(s.when, s.nano) }
func (s *fileStat) IsDir() bool        { return s.mode&0o170000 == 0o040000 }
func (s *fileStat) Sys() any           { return nil }

// statMode is 0 for a missing file. It follows links.
//
//slop:file_stat(self,name)
func statMode(name string) int

//slop:isize(word_get(self.h,41))
func statSize() int

//slop:isize(word_get(self.h,42))
func statTime() int

//slop:isize(word_get(self.h,62))
func statNano() int

func Stat(name string) (FileInfo, error) {
	mode := statMode(name)
	if mode == 0 {
		return nil, &PathError{Op: "stat", Path: name, Err: missing{}}
	}
	return &fileStat{name[lastSlash(name)+1:], mode, int64(statSize()), int64(statTime()), int64(statNano())}, nil
}

func lastSlash(s string) int {
	i := len(s) - 1
	for i >= 0 && s[i] != '/' {
		i--
	}
	return i
}

// Exit stops with a code below 256.
func Exit(code int) {
	setExit(code)
	panic("exit")
}

//slop:word_set(self.h,43,usize(code)+1)
func setExit(code int)

//slop:env_value(name)
func Getenv(name string) string

func LookupEnv(name string) (string, bool) {
	s := Getenv(name)
	return s, s != ""
}

//slop:working_dir()
func workingDir() string

func Getwd() (string, error) { return workingDir(), nil }

//slop:real_path(name)
func RealPath(name string) string

// listDir gives a kind and a name for each entry, each ending in a zero byte.
//
//slop:list_dir(path)
func listDir(path string) string

type dirEntry struct {
	name string
	kind byte
	dir  string
}

func (e *dirEntry) Name() string { return e.name }
func (e *dirEntry) IsDir() bool  { return e.kind == '2' }
func (e *dirEntry) Type() fs.FileMode {
	switch e.kind {
	case '1':
		return 0
	case '2':
		return fs.ModeDir
	case '3':
		return fs.ModeSymlink
	}
	return fs.ModeIrregular
}
func (e *dirEntry) Info() (fs.FileInfo, error) { return Stat(e.dir + "/" + e.name) }

func ReadDir(path string) ([]DirEntry, error) {
	s := listDir(path)
	if s == "" {
		return nil, &PathError{Op: "open", Path: path, Err: missing{}}
	}
	var out []DirEntry
	at := 1
	for at < len(s) {
		end := at + 1
		for s[end] != 0 {
			end++
		}
		out = append(out, &dirEntry{s[at+1 : end], s[at], path})
		at = end + 1
	}
	return out, nil
}

//slop:save_file(path,data)
func saveFile(path, data string) bool

func WriteFile(path string, data []byte, perm FileMode) error {
	if !saveFile(path, string(data)) {
		return &PathError{Op: "open", Path: path, Err: missing{}}
	}
	return nil
}

//slop:make_dirs(path)
func makeDirs(path string) bool

func MkdirAll(path string, perm FileMode) error {
	if !makeDirs(path) {
		return &PathError{Op: "mkdir", Path: path, Err: missing{}}
	}
	return nil
}

// ReadText is ReadFile without the slice of bytes.
func ReadText(name string) (string, bool) {
	s := readAll(name)
	return s, readError() == 0
}

//slop:run_quietly("/bin/rm","--",path,"")
func remove(path string) bool

func Remove(path string) error {
	if !remove(path) {
		return &PathError{Op: "remove", Path: path, Err: missing{}}
	}
	return nil
}

//slop:run_quietly("/usr/bin/touch","-cd",when,path)
func touch(when, path string) bool

func Chtimes(path string, read, changed time.Time) error {
	digits := []byte("000000000")
	for i, n := 8, changed.Nanosecond(); n > 0; i, n = i-1, n/10 {
		digits[i] = byte('0' + n%10)
	}
	seconds := ""
	for n := changed.Unix(); n > 0; n /= 10 {
		seconds = string(rune('0'+n%10)) + seconds
	}
	if !touch("@"+seconds+"."+string(digits), path) {
		return &PathError{Op: "chtimes", Path: path, Err: missing{}}
	}
	return nil
}
