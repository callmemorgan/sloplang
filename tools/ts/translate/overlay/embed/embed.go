package embed

// tree is the first value of a variable below a //go:embed comment. It gets the
// name and the contents of each file, in the order that FS wants. The name of a
// folder ends in a slash.
func tree(parts ...string) FS {
	files := make([]file, len(parts)/2)
	for i := range files {
		files[i].name, files[i].data = parts[2*i], parts[2*i+1]
	}
	return FS{&files}
}
