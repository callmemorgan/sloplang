#ifndef SLOP_WASM_H
#define SLOP_WASM_H

// The native checker selects this target before generating C. Keep the
// byte, collection and stdio code shared with native builds, with no
// substitutes for unsupported host services.
#ifndef SLOP_WASM_TARGET
#error "Generate C with slopc --target wasm32-wasi before compiling for WASI"
#endif
#if !defined(__wasi__) || !defined(__wasm32__)
#error "Slop's wasm32-wasi output requires a wasm32-wasi C toolchain"
#endif
_Static_assert(SIZE_MAX == UINT32_MAX, "wasm32-wasi requires 32-bit usize");

#ifdef SLOP_WASM_STANDALONE
#include "wasm_search.h"
#endif

#endif
