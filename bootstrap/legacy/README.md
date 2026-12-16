# Historical C host

The seven C files here stay unchanged from [`35d22dd`](https://github.com/callmemorgan/sloplang/tree/35d22dde10db28ebc61fc0d0b460c46524613e31/bootstrap) to support older compiler outputs, independent rebuilds and standalone lab drivers. [`lookups.slop`](lookups.slop) provides the linear lookup adapter for [`make build/previous`](../snapshot/README.md#reproducing-the-transition-from-the-previous-compiler).

The [syntax adapter](lower.slop) uses the current parser to expand newer forms before the older compiler checks the intermediate source. The intermediate compiler checks every body even in an edit session. Its archived cache cannot restore the equality helpers that a reused function calls.

Normal native builds work without this directory. See [what runs in Slop](../README.md#what-runs-in-slop) and the [cold build test](../test_c_bootstrap.py).
