package core

// Queued work waits for RunAndWait and then runs in the order that
// --singleThreaded gives in Go.
func NewWorkGroup(singleThreaded bool) WorkGroup { return &singleThreadedWorkGroup{} }
