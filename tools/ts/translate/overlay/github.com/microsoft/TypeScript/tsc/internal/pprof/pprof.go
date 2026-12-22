// Package pprof leaves out profiling.
package pprof

import "io"

type ProfileSession struct{}

func BeginProfiling(profileDir string, logWriter io.Writer) *ProfileSession { return nil }
func (p *ProfileSession) Stop()                                             {}
