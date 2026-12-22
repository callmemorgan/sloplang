// Command one is tsc as a single pass on one thread: it reads tsconfig.json,
// checks the program and writes the output, without watch or build mode. The
// TS_LIBS variable names the directory of the lib.*.d.ts files.
package main

import (
	"context"
	"errors"
	"io"
	"os"
	"path/filepath"
	"time"

	"github.com/microsoft/TypeScript/tsc/internal/execute"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
	"github.com/microsoft/TypeScript/tsc/internal/vfs"
)

type disk struct{}

func (disk) CaseSensitivity() tspath.CaseSensitivity { return tspath.CaseSensitive }
func (disk) FileExists(path tspath.RootedFilePath) bool {
	s, err := os.Stat(string(path))
	return err == nil && !s.IsDir()
}
func (disk) DirectoryExists(path tspath.RootedDirectoryPath) bool {
	s, err := os.Stat(string(path))
	return err == nil && s.IsDir()
}
func (disk) ReadFile(path tspath.RootedFilePath) (string, bool) {
	b, err := os.ReadFile(string(path))
	if err != nil {
		return "", false
	}
	return decode(string(b)), true
}

// decode drops a byte order mark. It leaves UTF-16 files alone.
func decode(s string) string {
	if len(s) >= 3 && s[:3] == "\ufeff" {
		return s[3:]
	}
	return s
}

func (disk) GetAccessibleEntries(path tspath.RootedDirectoryPath) vfs.Entries {
	out := vfs.Entries{Symlinks: map[string]struct{}{}}
	entries, err := os.ReadDir(string(path))
	if err != nil {
		return out
	}
	for _, e := range entries {
		dir, file, link := e.IsDir(), e.Type().IsRegular(), false
		if !dir && !file {
			s, err := os.Stat(string(path) + "/" + e.Name())
			if err != nil {
				continue
			}
			dir, file, link = s.IsDir(), s.Mode().IsRegular(), true
		}
		if dir {
			out.Directories = append(out.Directories, e.Name())
		} else if file {
			out.Files = append(out.Files, e.Name())
		} else {
			continue
		}
		if link {
			out.Symlinks[e.Name()] = struct{}{}
		}
	}
	return out
}
func (disk) Stat(path tspath.RootedPath) vfs.FileInfo {
	s, err := os.Stat(string(path))
	if err != nil {
		return nil
	}
	return s
}
func (disk) Realpath(path tspath.RootedPath) tspath.RootedPath {
	p, err := filepath.EvalSymlinks(string(path))
	if err != nil {
		return path
	}
	return tspath.RootedPath(p)
}
func (disk) WriteFile(path tspath.RootedFilePath, data string) error {
	if err := os.WriteFile(string(path), []byte(data), 0o644); err == nil {
		return nil
	}
	if err := os.MkdirAll(filepath.Dir(string(path)), 0o755); err != nil {
		return err
	}
	return os.WriteFile(string(path), []byte(data), 0o644)
}

var errNever = errors.New("not supported")

func (disk) AppendFile(path tspath.RootedFilePath, data string) error               { return errNever }
func (disk) Remove(path tspath.RootedPath) error                                    { return errNever }
func (disk) Chtimes(path tspath.RootedPath, aTime time.Time, mTime time.Time) error { return errNever }

type system struct {
	cwd, libs tspath.RootedDirectoryPath
	start     time.Time
}

func (s *system) Writer() io.Writer                                 { return os.Stdout }
func (s *system) ErrorWriter() io.Writer                            { return os.Stderr }
func (s *system) FS() vfs.FS                                        { return disk{} }
func (s *system) DefaultLibraryPath() tspath.RootedDirectoryPath    { return s.libs }
func (s *system) GetCurrentDirectory() tspath.RootedDirectoryPath   { return s.cwd }
func (s *system) WriteOutputIsTTY() bool                            { return false }
func (s *system) GetWidthOfTerminal() int                           { return 0 }
func (s *system) GetEnvironmentVariable(name string) (string, bool) { return "", false }
func (s *system) Spawn(command []string, dir string, stderr io.Writer) (io.ReadWriteCloser, error) {
	return nil, errNever
}
func (s *system) Now() time.Time            { return time.Now() }
func (s *system) SinceStart() time.Duration { return time.Since(s.start) }

func main() {
	cwd, err := os.Getwd()
	libs := os.Getenv("TS_LIBS")
	if err != nil || libs == "" {
		io.WriteString(os.Stderr, "set TS_LIBS to the directory of lib.d.ts\n")
		os.Exit(2)
	}
	s := &system{tspath.RootedDirectoryPathFromAbsolute(cwd), tspath.RootedDirectoryPathFromAbsolute(libs), time.Now()}
	args := append([]string{}, os.Args[1:]...)
	result := execute.CommandLine(context.Background(), s, append(args, "--singleThreaded"), nil)
	os.Exit(int(result.Status))
}
