package api

import "errors"

func (ctx *internalContext) Serve(options ServeOptions) (ServeResult, error) {
	return ServeResult{}, errors.New("this build has no server")
}

func (ctx *internalContext) Watch(options WatchOptions) error {
	return errors.New("this build has no watch mode")
}

func (*apiHandler) stop() {}
