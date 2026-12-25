package main

import (
	"context"
	"io"
	"os"
	"path/filepath"
	"time"

	"github.com/microsoft/TypeScript/tsc/internal/execute"
	"github.com/microsoft/TypeScript/tsc/internal/tspath"
	"github.com/microsoft/TypeScript/tsc/internal/vfs"
	"slop"
)

// Every question to the disk goes through here, so that a saved state knows
// what its answer depends on.

func (disk) FileExists(path tspath.RootedFilePath) bool {
	s, err := os.Stat(string(path))
	if err == nil && !s.IsDir() {
		slop.Ask('f', string(path), "")
		return true
	}
	slop.Ask('F', string(path), "")
	return false
}

func (disk) DirectoryExists(path tspath.RootedDirectoryPath) bool {
	s, err := os.Stat(string(path))
	if err == nil && s.IsDir() {
		slop.Ask('d', string(path), "")
		return true
	}
	slop.Ask('D', string(path), "")
	return false
}

func (disk) ReadFile(path tspath.RootedFilePath) (string, bool) {
	s, ok := os.ReadText(string(path))
	if slop.Asking {
		if !ok {
			slop.Ask('F', string(path), "")
		} else if slop.Source {
			slop.Ask('s', string(path), slop.Hash(s))
		} else {
			slop.Ask('c', string(path), slop.Hash(s))
		}
	}
	if len(s) >= 3 && s[:3] == "\ufeff" {
		s = s[3:]
	}
	return s, ok
}

func (disk) GetAccessibleEntries(path tspath.RootedDirectoryPath) vfs.Entries {
	out := vfs.Entries{Symlinks: map[string]struct{}{}}
	entries, err := os.ReadDir(string(path))
	if slop.Asking {
		kind := byte('l')
		if slop.Globbing {
			kind = 'g'
		}
		slop.Ask(kind, string(path), os.Listing(string(path)))
	}
	if err != nil {
		return out
	}
	for _, e := range entries {
		dir, file, link := e.IsDir(), e.Type().IsRegular(), false
		if !dir && !file {
			name := string(path) + "/" + e.Name()
			s, err := os.Stat(name)
			if err != nil {
				slop.Ask('F', name, "")
				slop.Ask('D', name, "")
				continue
			}
			dir, file, link = s.IsDir(), s.Mode().IsRegular(), true
			if dir {
				slop.Ask('d', name, "")
			} else if file {
				slop.Ask('f', name, "")
			} else {
				slop.Ask('?', name, "")
			}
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
	slop.Ask('?', string(path), "")
	s, err := os.Stat(string(path))
	if err != nil {
		return nil
	}
	return s
}

func (disk) Realpath(path tspath.RootedPath) tspath.RootedPath {
	p, err := filepath.EvalSymlinks(string(path))
	if err != nil {
		slop.Ask('F', string(path), "")
		slop.Ask('D', string(path), "")
		return path
	}
	slop.Ask('r', string(path), p)
	return tspath.RootedPath(p)
}

// A saved state is only for runs that leave the disk alone.
func (disk) WriteFile(path tspath.RootedFilePath, data string) error {
	slop.Ask('?', string(path), "")
	if err := os.WriteFile(string(path), []byte(data), 0o644); err == nil {
		return nil
	}
	if err := os.MkdirAll(filepath.Dir(string(path)), 0o755); err != nil {
		return err
	}
	return os.WriteFile(string(path), []byte(data), 0o644)
}

// held keeps what the program prints until it is done.
type held struct{}

func (held) Write(b []byte) (int, error) {
	slop.Out = append(slop.Out, b...)
	return len(b), nil
}

func (s *system) Writer() io.Writer {
	if slop.Asking {
		return held{}
	}
	return os.Stdout
}

func main() {
	cwd, err := os.Getwd()
	libs := os.Getenv("TS_LIBS")
	if err != nil || libs == "" {
		io.WriteString(os.Stderr, "set TS_LIBS to the directory of lib.d.ts\n")
		os.Exit(2)
	}
	s := &system{tspath.RootedDirectoryPathFromAbsolute(cwd), tspath.RootedDirectoryPathFromAbsolute(libs), time.Now()}
	slop.Asking = slop.Wanted()
	slop.Globbing = slop.Asking
	result := execute.CommandLine(context.Background(), s, os.Args[1:], nil)
	os.Stdout.Write(slop.Out)
	os.Exit(int(result.Status))
}

// resumed runs in place of main in a program that starts from a saved heap.
func resumed() {
	status := execute.Resume()
	os.Stdout.Write(slop.Out)
	os.Exit(status)
}
