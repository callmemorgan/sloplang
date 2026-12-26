package os

import (
	"io"
	"io/fs"
	"slices"
	"syscall"
	"time"
)

var Args []string = args()

func args() []string {
	out := []string{"program"}
	if all := listed("cmdline"); len(all) > 0 {
		out[0] = all[0]
	}
	for i := 0; i < argCount(); i++ {
		out = append(out, argAt(i))
	}
	return out
}

// listed gives what Linux says this program was started with. Each part ends in
// a zero byte.
func listed(what string) (out []string) {
	text := readPath("/proc/self/" + what)
	for at := 0; at < len(text); {
		end := at
		for end < len(text) && text[end] != 0 {
			end++
		}
		out = append(out, text[at:end])
		at = end + 1
	}
	return
}

// Environ leaves out the second entry for a name, like Go.
func Environ() (out []string) {
	seen := map[string]bool{}
	for _, entry := range listed("environ") {
		end := 0
		for end < len(entry) && entry[end] != '=' {
			end++
		}
		if entry != "" && (end == len(entry) || !seen[entry[:end]]) {
			seen[entry[:end]] = true
			out = append(out, entry)
		}
	}
	return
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
	text string // the whole file, once read is set
	read bool
	at   int
}

var Stdin = &File{name: "/dev/stdin"}
var Stdout = &File{fd: 1, name: "/dev/stdout"}
var Stderr = &File{fd: 2, name: "/dev/stderr"}

func Open(name string) (*File, error) {
	mode := statMode(name)
	if mode == 0 {
		return nil, &PathError{Op: "open", Path: name, Err: reason(name)}
	} else if err := unreadable(name, mode); err != nil {
		return nil, &PathError{Op: "open", Path: name, Err: err}
	} else if name == Stdin.name && !isFile(mode) {
		return &File{name: name}, nil
	}
	return &File{fd: 3, name: name}, nil
}

// unreadable is the error for a file that the program may not read. Opening a
// pipe or a device to find out could wait for someone else.
func unreadable(name string, mode int) error {
	switch {
	case mode&0o170000 == 0o140000:
		return syscall.ENXIO // Nobody can open a socket.
	case mode&0o444 == 0o444:
		return nil
	case isFile(mode) || mode&0o170000 == 0o040000:
		if n := openError(named(name)); n != 0 {
			return failure(n)
		}
	case RealPath(name) != "" && !shell(`test -r "$0"`, name):
		return syscall.EACCES
	}
	return nil
}

//slop:isize(open_error(name))
func openError(name string) int

// named is a path that Slop doesn't take for standard input.
func named(path string) string {
	if path == "-" {
		return "./-"
	}
	return path
}

// shell runs a command that finds a path in $0.
//
//slop:run_quietly("/bin/sh","-c",command,path)
func shell(command, path string) bool

func (f *File) Name() string { return f.name }
func (f *File) Fd() uintptr  { return uintptr(f.fd) }
func (f *File) Close() error { return nil }

func (f *File) Stat() (FileInfo, error) { return Stat(f.name) }

//slop:next_input(usize(most))
func nextInput(most int) string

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
	if f.fd == 0 && !f.read {
		return f.next(b)
	} else if err := f.load(); err != nil {
		return 0, err
	}
	if f.at >= len(f.text) && len(b) > 0 {
		return 0, io.EOF
	}
	n := copy(b, f.text[min(f.at, len(f.text)):])
	f.at += n
	return n, nil
}

// next reads what has arrived on standard input. If that's a file, it fills all
// of b.
func (f *File) next(b []byte) (n int, err error) {
	for n < len(b) {
		s := nextInput(len(b) - n)
		n += copy(b[n:], s)
		if s == "" || n < len(b) && !isFile(statMode("/dev/fd/0")) {
			break
		}
	}
	f.at += n
	if n > 0 || len(b) == 0 {
		return n, nil
	} else if readError() != 0 {
		return 0, &PathError{Op: "read", Path: f.name, Err: failure(readError())}
	}
	return 0, io.EOF
}

func isFile(mode int) bool { return mode&0o170000 == 0o100000 }

func (f *File) Seek(offset int64, whence int) (int64, error) {
	if f.fd == 0 && !f.read {
		mode := statMode("/dev/fd/0")
		if mode == 0 || RealPath(f.name) == DevNull {
			return 0, nil // There is nothing to read, and so only one place to be.
		} else if !isFile(mode) {
			return 0, &PathError{Op: "seek", Path: f.name, Err: syscall.ESPIPE}
		} else if whence == io.SeekCurrent && offset == 0 {
			return int64(f.at), nil
		}
	}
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
		return nil, &PathError{Op: "readdirent", Path: f.name, Err: err.(*PathError).Err}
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

//slop:print_error(s)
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
	if mode == 0 {
		return failure(statError())
	} else if mode&0o170000 == 0o040000 {
		return syscall.EISDIR
	}
	return syscall.EACCES
}

// failure is Go's error for a number from the system. The numbers above 34 are
// others in the files that the translator picks for package syscall.
func failure(number int) error {
	switch {
	case number == 36:
		return syscall.ENAMETOOLONG
	case number == 40:
		return syscall.ELOOP
	case number > 34:
		return syscall.EIO
	}
	return syscall.Errno(number)
}

func readAll(name string) string { return readPath(named(name)) }

//slop:read_all(name)
func readPath(name string) string

// readError is why the last read or write failed.
//
//slop:isize(heap_get(self.h,40))
func readError() int

func ReadFile(name string) ([]byte, error) {
	s := readAll(name)
	if n := readError(); n != 0 {
		op, err := "open", failure(n)
		if err == syscall.EISDIR {
			op = "read"
		}
		return nil, &PathError{Op: op, Path: name, Err: err}
	}
	return []byte(s), nil
}

const (
	ModeDir        = fs.ModeDir
	ModeAppend     = fs.ModeAppend
	ModeExclusive  = fs.ModeExclusive
	ModeTemporary  = fs.ModeTemporary
	ModeSymlink    = fs.ModeSymlink
	ModeDevice     = fs.ModeDevice
	ModeNamedPipe  = fs.ModeNamedPipe
	ModeSocket     = fs.ModeSocket
	ModeSetuid     = fs.ModeSetuid
	ModeSetgid     = fs.ModeSetgid
	ModeCharDevice = fs.ModeCharDevice
	ModeSticky     = fs.ModeSticky
	ModeIrregular  = fs.ModeIrregular
	ModeType       = fs.ModeType
	ModePerm       = fs.ModePerm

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
	switch s.mode & 0o170000 {
	case 0o010000:
		m |= fs.ModeNamedPipe
	case 0o020000:
		m |= fs.ModeDevice | fs.ModeCharDevice
	case 0o040000:
		m |= fs.ModeDir
	case 0o060000:
		m |= fs.ModeDevice
	case 0o120000:
		m |= fs.ModeSymlink
	case 0o140000:
		m |= fs.ModeSocket
	}
	if s.mode&0o4000 != 0 {
		m |= fs.ModeSetuid
	}
	if s.mode&0o2000 != 0 {
		m |= fs.ModeSetgid
	}
	if s.mode&0o1000 != 0 {
		m |= fs.ModeSticky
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

// statError is why the last statMode or linkMode was 0.
//
//slop:isize(heap_get(self.h,63))
func statError() int

//slop:isize(heap_get(self.h,41))
func statSize() int

//slop:isize(heap_get(self.h,42))
func statTime() int

//slop:isize(heap_get(self.h,62))
func statNano() int

func Stat(name string) (FileInfo, error) {
	mode := statMode(name)
	if mode == 0 && (name == Stdin.name || name == Stdout.name || name == Stderr.name) {
		mode = statMode(DevNull) // Go opens that when it starts without one of them.
	}
	if mode == 0 {
		return nil, &PathError{Op: "stat", Path: name, Err: failure(statError())}
	}
	return &fileStat{baseName(name), mode, int64(statSize()), int64(statTime()), int64(statNano())}, nil
}

func Lstat(name string) (FileInfo, error) {
	mode := linkMode(name)
	if mode == 0 {
		return nil, &PathError{Op: "lstat", Path: name, Err: failure(statError())}
	}
	return &fileStat{baseName(name), mode, int64(statSize()), int64(statTime()), int64(statNano())}, nil
}

func baseName(path string) string {
	path = trimSlashes(path)
	if path == "/" {
		return path
	}
	return path[lastSlash(path)+1:]
}

func trimSlashes(path string) string {
	for len(path) > 1 && path[len(path)-1] == '/' {
		path = path[:len(path)-1]
	}
	return path
}

// parentDir is where a file is. A name alone is in the working directory.
func parentDir(path string) string {
	switch i := lastSlash(path); i {
	case -1:
		return "."
	case 0:
		return "/"
	default:
		return path[:i]
	}
}

func lastSlash(s string) int {
	i := len(s) - 1
	for i >= 0 && s[i] != '/' {
		i--
	}
	return i
}

// Exit is for calls outside main. In main, the translator takes care of it.
// This isn't a panic, because a recover could catch that.
//
//slop:stop("os.Exit only works in main")
func Exit(code int)

//slop:env_value(name)
func envValue(name string) string

func Getenv(name string) string {
	s, _ := lookup(name)
	return s
}

func LookupEnv(name string) (string, bool) {
	s, valid := lookup(name)
	return s, s != "" || valid && slices.Contains(Environ(), name+"=")
}

func lookup(name string) (value string, valid bool) {
	for i := 0; i < len(name); i++ {
		if name[i] == '=' {
			return "", false // This would find the name before the sign.
		}
	}
	return envValue(name), true
}

func Executable() (string, error) { return RealPath("/proc/self/exe"), nil }

//slop:working_dir()
func workingDir() string

func Getwd() (string, error) {
	here := workingDir()
	// Like Go, prefer the way in which the shell got here.
	if dir := Getenv("PWD"); dir != here && dir != "" && dir[0] == '/' && RealPath(dir) == here {
		return dir, nil
	}
	return here, nil
}

//slop:real_path(name)
func RealPath(name string) string

//slop:read_link(name)
func readLink(name string) string

func Readlink(name string) (string, error) {
	mode := linkMode(name)
	if mode == 0 {
		return "", &PathError{Op: "readlink", Path: name, Err: reason(name)}
	} else if mode&0o170000 != 0o120000 {
		return "", &PathError{Op: "readlink", Path: name, Err: syscall.EINVAL}
	}
	if len(name) > 11 && name[:11] == "/proc/self/" {
		return RealPath(name), nil // The command would read its own.
	}
	return readLink(name), nil
}

// listDir gives a kind and a name for each entry, each ending in a zero byte.
//
//slop:list_dir(path)
func listDir(path string) string

// Listing is what ReadDir starts from.
func Listing(path string) string { return listDir(path) }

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
	if s, err := e.Info(); err == nil {
		return s.Mode().Type()
	}
	return fs.ModeIrregular
}
func (e *dirEntry) Info() (fs.FileInfo, error) { return Lstat(e.dir + "/" + e.name) }
func (e *dirEntry) String() string             { return fs.FormatDirEntry(e) }

func ReadDir(path string) ([]DirEntry, error) {
	s := listDir(path)
	if s == "" {
		mode, err := statMode(path), error(syscall.EACCES)
		if mode == 0 {
			err = failure(statError())
		} else if mode&0o170000 != 0o040000 {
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

// pour writes to a pipe or a device, which a new file can't replace.
//
//slop:pour(path,data)
func pour(path, data string) bool

// numbered says whether pour can find an open file that has no path.
func numbered(path string) bool {
	return len(path) > 8 && path[:8] == "/dev/fd/" || len(path) > 14 && path[:14] == "/proc/self/fd/"
}

// replaceOpen writes to a place that others may have open, so it has to stay the
// same one. If that is a file, it loses what's in it first.
func replaceOpen(path, name string, data []byte) error {
	if !pour(path, string(data)) {
		return &PathError{Op: "open", Path: name, Err: syscall.EACCES}
	}
	return nil
}

// WriteFile replaces a file with a new one that only its owner can read. When
// the program ends, atExit gives each of them the permissions of the old file,
// or the ones asked for.
func WriteFile(path string, data []byte, perm FileMode) error {
	switch path {
	case Stdout.name, "/dev/fd/1", "/proc/self/fd/1":
		// A Darwin /dev/fd entry duplicates the descriptor, including its
		// current offset. A Linux procfs link reopens the underlying file.
		if isFile(linkMode("/dev/fd/1")) || !isFile(statMode("/dev/fd/1")) {
			writeOut(string(data))
			return nil
		}
		return replaceOpen("/dev/fd/1", path, data)
	case Stderr.name, "/dev/fd/2", "/proc/self/fd/2":
		if isFile(linkMode("/dev/fd/2")) || !isFile(statMode("/dev/fd/2")) {
			writeErr(string(data))
			return nil
		}
		return replaceOpen("/dev/fd/2", path, data)
	}
	name, mode := path, linkMode(path)
	if mode&0o170000 == 0o120000 {
		mode = statMode(path)
		if real := RealPath(path); real != "" {
			path = real
		} else if mode == 0 {
			return &PathError{Op: "open", Path: name, Err: reason(path)}
		} else if !numbered(path) {
			return &PathError{Op: "open", Path: name, Err: syscall.ENOENT}
		}
	}
	if folder := mode&0o170000 == 0o040000; mode != 0 && !folder {
		// A new file could replace one that the program must not write to.
		if mode&0o200 == 0 && !shell(`test -w "$0"`, path) {
			return &PathError{Op: "open", Path: name, Err: syscall.EACCES}
		} else if !isFile(mode) {
			return replaceOpen(path, name, data)
		}
	}
	if !saveFile(path, data) {
		op, err := "open", failure(readError())
		switch err {
		case syscall.EINVAL:
			err = reason(path) // It doesn't end in the name of a file.
		case syscall.EPERM:
			err = syscall.EACCES // Somebody else owns the old file.
		case syscall.ENOSPC, syscall.EIO:
			op = "write"
		}
		return &PathError{Op: op, Path: name, Err: err}
	}
	if real := RealPath(path); real != "" {
		path = real // It can have several names.
	}
	if replaced[path] {
		return nil
	}
	// chmod leaves out the bits in the umask when nobody is named.
	change := "=rwx" + without(perm)
	if mode != 0 {
		change, perm = octal(mode&0o777), FileMode(mode)
	}
	if perm&0o600 != 0o600 {
		chmod(change, []string{path}) // The next read or write has to fail.
		return nil
	}
	replaced[path] = true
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
	name := trimSlashes(path)
	parent := parentDir(name)
	var err error = syscall.EACCES
	switch {
	case linkMode(name) != 0:
		err = syscall.EEXIST
	case statError() != 2 || name == "" || statMode(parent) == 0:
		err = failure(statError())
	case makeDirs(name):
		limit(name, perm)
		return nil
	}
	return &PathError{Op: "mkdir", Path: path, Err: err}
}

// limit takes away what perm doesn't allow from a new directory. The umask has
// already done its part.
func limit(name string, perm FileMode) {
	if change := without(perm | ^FileMode(statMode(name))); change != "" {
		chmod(change[1:], []string{name})
	}
}

// without tells chmod to take away the bits that perm doesn't have.
func without(perm FileMode) (change string) {
	for i := 0; i < 9; i++ {
		if perm>>(8-i)&1 == 0 {
			change += "," + "ugo"[i/3:i/3+1] + "-" + "rwx"[i%3:i%3+1]
		}
	}
	return
}

//slop:make_dirs(path)
func makeDirs(path string) bool

func MkdirAll(path string, perm FileMode) error {
	// One command makes them all if there is nothing to take away.
	if perm&0o777 == 0o777 && path != "" && makeDirs(path) {
		return nil
	}
	// The rest is Go's own way.
	if mode := statMode(path); mode != 0 {
		if mode&0o170000 == 0o040000 {
			return nil
		}
		return &PathError{Op: "mkdir", Path: path, Err: syscall.ENOTDIR}
	}
	if parent := path[:max(lastSlash(trimSlashes(path)), 0)]; parent != "" {
		if err := MkdirAll(parent, perm); err != nil {
			return err
		}
	}
	err := Mkdir(path, perm)
	if err != nil && linkMode(path)&0o170000 == 0o040000 {
		return nil // The path ends in a dot.
	}
	return err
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
		err := syscall.EACCES
		if removeDir(path) {
			return nil
		} else if len(listDir(path)) > 1 && shell(`test -w "$0"`, parentDir(trimSlashes(path))) {
			err = syscall.ENOTEMPTY
		}
		return &PathError{Op: "remove", Path: path, Err: err}
	}
	real := path
	if isFile(linkMode(path)) {
		real = RealPath(path)
	}
	if !remove(path) {
		return &PathError{Op: "remove", Path: path, Err: reason(path)}
	}
	if replaced[real] {
		// Something else can take its name before the program ends.
		delete(replaced, real)
		for _, list := range written {
			for i, name := range list.paths {
				if name == real {
					list.paths = append(list.paths[:i], list.paths[i+1:]...)
					break
				}
			}
		}
	}
	return nil
}

//slop:run_quietly("/usr/bin/touch","-cd",when,path)
func touch(when, path string) bool

func Chtimes(path string, read, changed time.Time) error {
	if statMode(path) == 0 {
		return &PathError{Op: "chtimes", Path: path, Err: reason(path)}
	}
	if changed.IsZero() {
		return nil // It keeps the time that it has.
	}
	whole, part, sign := changed.Unix(), changed.Nanosecond(), ""
	if whole < 0 {
		whole, sign = -whole, "-"
		if part > 0 {
			whole, part = whole-1, 1e9-part
		}
	}
	digits := []byte("000000000")
	for i := 8; part > 0; i, part = i-1, part/10 {
		digits[i] = byte('0' + part%10)
	}
	seconds := string(rune('0' + whole%10))
	for whole /= 10; whole > 0; whole /= 10 {
		seconds = string(rune('0'+whole%10)) + seconds
	}
	name := path
	if path[0] == '-' {
		name = "./" + path // not an option
	}
	if !touch("@"+sign+seconds+"."+string(digits), name) {
		return &PathError{Op: "chtimes", Path: path, Err: reason(path)}
	}
	return nil
}
