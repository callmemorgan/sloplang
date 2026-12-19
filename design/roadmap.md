# Sloplang roadmap

**Next, we want to pass work between workers without losing track of who owns each buffer.** A bounded queue should tell the sender when it fills up or the receiver stops.

These are proposals with no target release date. Each milestone keeps its ID when priorities change. For completed work, see the [changelog](../CHANGELOG.md). The [language card](card.md#native-compiler) covers syntax you can use today.

For a bigger design choice, compare [seven possible futures for Slop](futures.md). Each path applies the same change to a log report and asks what Slop should make easiest for a model.

## Next up

### M6. Send owned data through a bounded queue

Try [handing off a byte buffer](feature-map.md#exchange-owned-data-between-workers) to a worker. A slow receiver should limit how much work the producer can queue.

**First test.** Use a queue with room for two messages. Fill it, try a third send and show who owns that buffer while the queue is full. After a successful send, reject use of the old owner. Reject a borrowed view as a message.

**How to judge it.** Stop the receiver with work still queued. Every waiting sender should get an outcome, every buffer should be released exactly once and a sibling worker should finish. Compare output with a serial run, record peak memory and check that an interrupted job with side effects is never retried automatically.

## How we choose features

Start with a program that needs the change. Prefer a library or tool when it can solve the problem just as safely. Test both working examples and code the compiler must reject. Count the extra work, including copies, allocations and retries.

The [feature map](feature-map.md) tracks open questions about functional pipelines, read-only record views, ownership and concurrent tasks. The [evaluation plan](lab.md#tests-that-could-change-the-design) explains how to test whether a change helps people and models solve real tasks, including the cost of failed attempts.

Have a small program that exposes one of these problems? [Share the example](../CONTRIBUTING.md#report-a-problem) along with the result you expected.
