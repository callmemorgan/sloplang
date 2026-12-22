package filepath

import "os"

func EvalSymlinks(path string) (string, error) {
	s := os.RealPath(path)
	if s == "" {
		return "", &os.PathError{Op: "lstat", Path: path, Err: os.ErrNotExist}
	}
	return s, nil
}
