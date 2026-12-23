package filepath

import "os"

func EvalSymlinks(path string) (string, error) {
	// For a full path, one question to the system is enough.
	if IsAbs(path) {
		if s := os.RealPath(path); s != "" {
			return s, nil
		}
	}
	return walkSymlinks(path)
}
