package zip

import "io"

// This replaces Go's init, which also registers Deflate. The reader for that in
// package compress/flate jumps backward with goto.
func init() {
	compressors.Store(Store, Compressor(func(w io.Writer) (io.WriteCloser, error) { return &nopCloser{w}, nil }))
	decompressors.Store(Store, Decompressor(io.NopCloser))
}
