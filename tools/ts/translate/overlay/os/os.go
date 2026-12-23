package os

import (
	"io"
	"io/fs"
	"syscall"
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

// File is one of the three standard streams, or a file or directory that
// was there when it was opened.
type File struct {
	fd   int
	name string
	text string
	read bool
	at   int
}

var Stdin = &File{name: "/dev/stdin"}
var Stdout = &File{fd: 1, name: "/dev/stdout"}
var Stderr = &File{fd: 2, name: "/dev/stderr"}

func Open(name string) (*File, error) {
	if statMode(name) == 0 {
		return nil, &PathError{Op: "open", Path: name, Err: reason(name)}
	}
	return &File{fd: 3, name: name}, nil
}

func (f *File) Name() string            { return f.name }
func (f *File) Fd() uintptr             { return uintptr(f.fd) }
func (f *File) Close() error            { return nil }
func (f *File) Stat() (FileInfo, error) { return Stat(f.name) }

// load reads the whole file the first time.
func (f *File) load() error {
	if !f.read {
		text := readAll(f.name)
		if readError() != 0 {
			return &PathError{Op: "read", Path: f.name, Err: reason(f.name)}
		}
		f.text, f.read = text, true
	}
	return nil
}

func (f *File) Read(b []byte) (int, error) {
	if err := f.load(); err != nil {
		return 0, err
	}
	if f.at >= len(f.text) && len(b) > 0 {
		return 0, io.EOF
	}
	n := copy(b, f.text[min(f.at, len(f.text)):])
	f.at += n
	return n, nil
}

func (f *File) Seek(offset int64, whence int) (int64, error) {
	if err := f.load(); err != nil {
		return 0, err
	}
	at := int(offset)
	switch whence {
	case io.SeekCurrent:
		at += f.at
	case io.SeekEnd:
		at += len(f.text)
	}
	if at < 0 {
		return 0, &PathError{Op: "seek", Path: f.name, Err: syscall.EINVAL}
	}
	f.at = at
	return int64(at), nil
}

// Readdirnames gives every name. It does not stop after n of them.
func (f *File) Readdirnames(n int) ([]string, error) {
	entries, err := ReadDir(f.name)
	if err != nil {
		return nil, &SyscallError{Syscall: "getdents64", Err: reason(f.name)}
	}
	names := make([]string, len(entries))
	for i, e := range entries {
		names[i] = e.Name()
	}
	return names, nil
}

type SyscallError struct {
	Syscall string
	Err     error
}

func (e *SyscallError) Error() string { return e.Syscall + ": " + e.Err.Error() }
func (e *SyscallError) Unwrap() error { return e.Err }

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

var (
	ErrInvalid    = fs.ErrInvalid
	ErrPermission = fs.ErrPermission
	ErrExist      = fs.ErrExist
	ErrNotExist   = fs.ErrNotExist
	ErrClosed     = fs.ErrClosed
)

func IsPermission(err error) bool { return isKind(err, ErrPermission) }
func IsNotExist(err error) bool   { return isKind(err, ErrNotExist) }
func IsExist(err error) bool      { return isKind(err, ErrExist) }

// isKind looks inside this package's own errors only, like Go.
func isKind(err, kind error) bool {
	switch e := err.(type) {
	case *PathError:
		err = e.Err
	case *SyscallError:
		err = e.Err
	}
	n, ok := err.(syscall.Errno)
	return err == kind || ok && n.Is(kind)
}

// reason works out why a file could not be opened.
func reason(name string) error {
	mode := statMode(name)
	if mode&0o170000 == 0o040000 {
		return syscall.EISDIR
	} else if mode != 0 {
		return syscall.EACCES
	}
	for i := lastSlash(name); i > 0; i = lastSlash(name[:i]) {
		if mode := statMode(name[:i]); mode&0o170000 == 0o040000 {
			break
		} else if mode != 0 {
			return syscall.ENOTDIR
		}
	}
	return syscall.ENOENT
}

//slop:read_all(name)
func readAll(name string) string

//slop:isize(word_get(self.h,40))
func readError() int

func ReadFile(name string) ([]byte, error) {
	s := readAll(name)
	if readError() != 0 {
		err := reason(name)
		if err == syscall.EISDIR {
			return nil, &PathError{Op: "read", Path: name, Err: err}
		}
		return nil, &PathError{Op: "open", Path: name, Err: err}
	}
	return []byte(s), nil
}

const (
	ModeDir     = fs.ModeDir
	ModeSymlink = fs.ModeSymlink
	ModePerm    = fs.ModePerm

	PathSeparator     = '/'
	PathListSeparator = ':'
	DevNull           = "/dev/null"
)

func IsPathSeparator(c uint8) bool { return c == PathSeparator }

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
	} else if s.mode&0o170000 == 0o120000 {
		m |= fs.ModeSymlink
	}
	return m
}
func (s *fileStat) ModTime() time.Time { return time.Unix(s.when, s.nano) }
func (s *fileStat) IsDir() bool        { return s.mode&0o170000 == 0o040000 }
func (s *fileStat) Sys() any           { return nil }

// statMode is 0 for a missing file. It follows links.
//
//slop:file_stat(self,name,true)
func statMode(name string) int

// linkMode is the same for the link itself.
//
//slop:file_stat(self,name,false)
func linkMode(name string) int

//slop:isize(word_get(self.h,41))
func statSize() int

//slop:isize(word_get(self.h,42))
func statTime() int

//slop:isize(word_get(self.h,62))
func statNano() int

func Stat(name string) (FileInfo, error) {
	mode := statMode(name)
	if mode == 0 {
		return nil, &PathError{Op: "stat", Path: name, Err: reason(name)}
	}
	return &fileStat{name[lastSlash(name)+1:], mode, int64(statSize()), int64(statTime()), int64(statNano())}, nil
}

func Lstat(name string) (FileInfo, error) {
	mode := linkMode(name)
	if mode == 0 {
		return nil, &PathError{Op: "lstat", Path: name, Err: reason(name)}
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
func (e *dirEntry) String() string             { return fs.FormatDirEntry(e) }

func ReadDir(path string) ([]DirEntry, error) {
	s := listDir(path)
	if s == "" {
		err := reason(path)
		switch err {
		case syscall.EISDIR:
			err = syscall.EACCES
		case syscall.EACCES:
			err = syscall.ENOTDIR
		}
		return nil, &PathError{Op: "open", Path: path, Err: err}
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

//slop:save_slice(self,path,data)
func saveFile(path string, data []byte) bool

// WriteFile replaces a file with a new one that only its owner can read. When
// the program ends, atExit gives each of them the permissions of the old file,
// or the ones asked for.
func WriteFile(path string, data []byte, perm FileMode) error {
	mode := linkMode(path)
	if mode&0o170000 == 0o120000 {
		path, mode = RealPath(path), statMode(path)
	}
	if !saveFile(path, data) {
		return &PathError{Op: "open", Path: path, Err: reason(path)}
	}
	if replaced[path] {
		return nil
	}
	replaced[path] = true
	// chmod leaves out the bits in the umask when nobody is named.
	change := map[FileMode]string{0o666: "=rw", 0o777: "=rwx"}[perm]
	if mode != 0 {
		change = octal(mode & 0o777)
	} else if change == "" {
		change = octal(int(perm & 0o777))
	}
	for _, list := range written {
		if list.change == change {
			list.paths = append(list.paths, path)
			return nil
		}
	}
	written = append(written, &changes{change, []string{path}})
	return nil
}

type changes struct {
	change string
	paths  []string
}

var written []*changes
var replaced = map[string]bool{}

func octal(mode int) string {
	return string([]byte{byte('0' + mode>>6&7), byte('0' + mode>>3&7), byte('0' + mode&7)})
}

func atExit() {
	for _, list := range written {
		for from := 0; from < len(list.paths); from += 500 {
			chmod(list.change, list.paths[from:min(from+500, len(list.paths))])
		}
	}
}

//slop:run_list(self,"/bin/chmod",change,paths)
func chmod(change string, paths []string) bool

func Mkdir(path string, perm FileMode) error {
	if linkMode(path) != 0 {
		return &PathError{Op: "mkdir", Path: path, Err: syscall.EEXIST}
	}
	if parent := path[:max(lastSlash(path), 0)]; parent != "" && statMode(parent) == 0 {
		return &PathError{Op: "mkdir", Path: path, Err: syscall.ENOENT}
	}
	return MkdirAll(path, perm)
}

//slop:make_dirs(path)
func makeDirs(path string) bool

func MkdirAll(path string, perm FileMode) error {
	if makeDirs(path) {
		return nil
	}
	// Name the first directory that couldn't be made, or the file in its place.
	end := 1
	for end < len(path) && (path[end] != '/' || isDir(path[:end])) {
		end++
	}
	err := syscall.EACCES
	if statMode(path[:end]) != 0 {
		err = syscall.ENOTDIR
	}
	return &PathError{Op: "mkdir", Path: path[:end], Err: err}
}

func isDir(path string) bool { return statMode(path)&0o170000 == 0o040000 }

// ReadText is ReadFile without the slice of bytes.
func ReadText(name string) (string, bool) {
	s := readAll(name)
	return s, readError() == 0
}

//slop:run_quietly("/bin/rm","--",path,"")
func remove(path string) bool

//slop:run_quietly("/bin/rmdir","--",path,"")
func removeDir(path string) bool

func Remove(path string) error {
	if linkMode(path)&0o170000 == 0o040000 {
		if removeDir(path) {
			return nil
		} else if len(listDir(path)) > 1 {
			return &PathError{Op: "remove", Path: path, Err: syscall.ENOTEMPTY}
		}
		return &PathError{Op: "remove", Path: path, Err: syscall.EACCES}
	}
	if !remove(path) {
		return &PathError{Op: "remove", Path: path, Err: reason(path)}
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
		return &PathError{Op: "chtimes", Path: path, Err: reason(path)}
	}
	return nil
}
