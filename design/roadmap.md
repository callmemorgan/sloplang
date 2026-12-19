# Sloplang roadmap

**Next, we want to reuse more compiler work after an edit to an imported file.** In parallel, we want to find out which proofs can safely survive the same edit.

Everything below is a proposal with no target release date. See the [changelog](../CHANGELOG.md) for released work and changes on `main`, or the [language card](card.md#native-compiler) for syntax that works today.

For a bigger design choice, compare [seven possible futures for Slop](futures.md). Each path applies the same change to a log report and asks what Slop should make easiest for a model.

## Next up

### Reuse work across imported files

[The outline tool](../tools/outline.slop) imports [Slop's tokenizer](../compiler/tokenizer.slop). Changing the body of `letter` invalidates the [disk cache](../bootstrap/README.md#persistent-native-cache) for the whole program. At [`8ceb1b3`](https://github.com/callmemorgan/sloplang/commit/8ceb1b3a6a3290f3d2e86f6b56446ba296a01693), that meant rechecking all 18 functions, including `number`, which reads digits and never calls `letter`.

After [building Slop](../README.md#build-and-run), you can trace callers from `letter` to `main`.

```sh
./slop focus letter --file tools/outline.slop --root . --callers --transitive
```

Focus already shows where `letter` is used. The compiler still needs to work out which cached results stay valid after an edit.

**First test.** Edit only the body of `letter`. The compiler should recheck `letter`, reuse an unrelated function like `number` and produce C that matches a clean build byte for byte. If the edit breaks `letter`, it should report the same error at the same location as a clean build. When dependencies are uncertain, it should fall back to a full check.

**How to judge it.** Extend [the clean-build comparison](building-slop.md#check-a-build-against-a-clean-process) to cover changes in imported signatures, effects and file paths. Measure cache read and write time alongside compile time, since extra cache work can still make a small build slower.

### Reuse proofs across an edit

Today [Focus proofs](verification.md#what-focus-proves-today) start from scratch each time. In [the payment example](../tools/focus.md#check-a-payment), changing the body of `transfer` should require a new proof of that helper. Once it passes, callers could reuse proofs that depend only on its unchanged contract.

**First test.** Change `dst+n` to `n+dst` in the body. Reprove the helper and reuse the proof of `pay`. Then strengthen the helper's precondition and make sure the caller is checked again. A broken or unproved helper must block the result even if the contract stayed the same.

**How to judge it.** Compare every result with a clean proof. Include changed imports, types, contracts, target widths and solver settings. Preserve strict source revisions for edits. [Replaying a witness](../tools/focus.md#when-a-helper-promises-too-little) still needs the current helper body.

## After that

| Problem to solve | A useful first result |
| --- | --- |
| A type change needs several coordinated edits. | Preview a new `Cancelled` case in [`Reply`](../examples/reply.slop) and the affected matches together. Reject a stale preview and verify that the new reply prints. |
| A borrow error can be hard to trace. | Point to both the write that failed and the view that still holds the data. Show where that view leaves scope. |
| Programs need collections beyond vectors. | Build an [inventory report](feature-map.md#three-projects-that-test-the-design) with a typed map. Merge duplicate items, report malformed rows by line number and print results in a stable order. |
| Workers need a way to exchange owned data. | Send a byte buffer through a bounded queue. Reject a borrowed view and release queued buffers if the receiver stops. |

## How we choose features

Start with a program that needs the change. Prefer a library or tool when it can solve the problem just as safely. Test both working examples and code the compiler must reject. Count the extra work, including copies, allocations and retries.

The [feature map](feature-map.md) tracks open questions about functional pipelines, read-only record views, ownership and concurrent tasks. The [evaluation plan](lab.md#tests-that-could-change-the-design) explains how to test whether a change helps people and models solve real tasks, including the cost of failed attempts.

Have a small program that exposes one of these problems? [Share the example](../CONTRIBUTING.md#report-a-problem) along with the result you expected.
