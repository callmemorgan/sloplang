# Sloplang roadmap

**Next, we want to reuse more compiler work after an edit to an imported file.** In parallel, we want the proof tools to check whether a caller meets a function's requirements.

Everything below is a proposal with no target release date. See the [changelog](../CHANGELOG.md) for released work and changes on `main`, or the [language card](card.md#native-compiler) for syntax that works today.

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

### Check a contract where a function is called

The [scalar lab](lab.md) can prove that [`transfer`](../examples/transfer.slop) moves money between two balances under stated conditions. It checks one function at a time, so it assumes the caller supplies two distinct balances and a valid amount.

**First test.** Check that the caller uses two separate fields, has enough funds and leaves room in the destination. For balances of `10` and `3`, a transfer of `4` should leave `6` and `7`. A request for `11` should show why the source balance is too small. Passing the same field twice should fail even for a transfer of `0`.

Start with a separate proof job so ordinary builds stay independent of a solver. See the [verification design](verification.md) for the proposed rules.

## After that

| Problem to solve | A useful first result |
| --- | --- |
| A type change needs several coordinated edits. | Preview a new `Cancelled` case in [`Reply`](../examples/reply.slop) and the affected matches together. Reject a stale preview and verify that the new reply prints. |
| A borrow error can be hard to trace. | Point to both the write that failed and the view that still holds the data. Show where that view leaves scope. |
| Programs need collections beyond vectors. | Build an [inventory report](feature-map.md#three-projects-that-test-the-design) with a typed map. Merge duplicate items, report malformed rows by line number and print results in a stable order. |
| Yard needs to check two workspaces at once. | Give each [command its own working directory](feature-map.md#check-two-workspaces-at-once). Separately, let a runner [save a small attempt record](feature-map.md#save-a-small-attempt-record) that can survive a restart. |
| Workers need a way to exchange owned data. | Send a byte buffer through a bounded queue. Reject a borrowed view and release queued buffers if the receiver stops. |

## How we choose features

Start with a program that needs the change. Prefer a library or tool when it can solve the problem just as safely. Test both working examples and code the compiler must reject. Count the extra work, including copies, allocations and retries.

The [feature map](feature-map.md) tracks open questions about functional pipelines, read-only record views, ownership and concurrent tasks. The [evaluation plan](lab.md#tests-that-could-change-the-design) explains how to test whether a change helps people and models solve real tasks, including the cost of failed attempts.

Have a small program that exposes one of these problems? [Share the example](../CONTRIBUTING.md#report-a-problem) along with the result you expected.
