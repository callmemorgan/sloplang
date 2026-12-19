# Sloplang roadmap

**Next, we want Focus to help you change a type and all the code that uses it in one preview.** We also want the compiler to explain a blocked write by showing the borrow that prevents it.

These are proposals with no target release date. Each milestone keeps its ID when priorities change. For completed work, see the [changelog](../CHANGELOG.md). The [language card](card.md#native-compiler) covers syntax you can use today.

For a bigger design choice, compare [seven possible futures for Slop](futures.md). Each path applies the same change to a log report and asks what Slop should make easiest for a model.

## Next up

### M3. Preview a type change and its matches together

Suppose a worker needs to reply with `Cancelled`. Try [adding that case to the worker example](../tools/focus.md#add-a-reply-case). Every function that handles a reply needs to decide what to do with the new case.

**First test.** Ask Focus to preview the change to `Reply`, update every affected `match` and add a call that exercises the new case. Leave one arm out and the preview should point to the incomplete match. Edit any source file after preparing the preview and Focus should reject the stale revision.

**How to judge it.** Apply the preview to a temporary copy. Check that a clean build agrees, unrelated names and comments stay intact, and the example prints `cancelled` along with its original output. Repeat with a type imported by two files.

### M4. Show why a borrow blocks a write

Suppose you take a view of a vector and later append an item. Growing the vector could move the data the view points to. A useful error should show how long that view stays live.

**First test.** Point to the write, the line that created the view and the end of its scope. Moving the write after that scope should pass. A write to a separate field should still work while the view is live.

**How to judge it.** Check the same source locations in a terminal and in Focus JSON. Include a view created in a nested block and a write passed through a helper. Measure how often a person or model can fix the problem without copying the data.

## After that

| Milestone | A useful first result |
| --- | --- |
| M5. Typed maps | Build an [inventory report](feature-map.md#three-projects-that-test-the-design) that merges duplicate items, reports malformed rows by line number and prints results in a stable order. |
| M6. Bounded worker queues | [Send an owned byte buffer](feature-map.md#exchange-owned-data-between-workers) through a queue with a fixed capacity. Reject a borrowed view and release queued buffers if the receiver stops. |

## How we choose features

Start with a program that needs the change. Prefer a library or tool when it can solve the problem just as safely. Test both working examples and code the compiler must reject. Count the extra work, including copies, allocations and retries.

The [feature map](feature-map.md) tracks open questions about functional pipelines, read-only record views, ownership and concurrent tasks. The [evaluation plan](lab.md#tests-that-could-change-the-design) explains how to test whether a change helps people and models solve real tasks, including the cost of failed attempts.

Have a small program that exposes one of these problems? [Share the example](../CONTRIBUTING.md#report-a-problem) along with the result you expected.
