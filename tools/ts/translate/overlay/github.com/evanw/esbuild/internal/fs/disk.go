package fs

import "os"

// Files count as too new to recognize again, so a second build reads them.
func modKey(path string) (ModKey, error) { return ModKey{}, modKeyUnusable }

func (fp goFilepath) evalSymlinks(path string) (string, error) {
	if real := os.RealPath(path); real != "" {
		return real, nil
	}
	_, err := os.Lstat(path)
	if err == nil {
		_, err = os.Stat(path)
	}
	return "", err
}

// Yarn's zip files are read as ordinary files.
func (fs *zipFS) checkForZip(path string, kind EntryKind) (*zipFile, string) { return nil, "" }
