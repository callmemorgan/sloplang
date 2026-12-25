# Decisions made after the freeze

Written 2026-12-24 21:01 PST, while the first round was at 758 of 1,360 conversations. The coordinating agent had seen single progress lines (solved or not, tokens) but no totals and no comparison between languages.

1. A second round with the same protocol, tasks, cards, runner, models and effort follows the first in `results/second`. Only the seed for the order differs (20261225). Reason: one conversation for each cell gives wide intervals, and the quota allows it.
2. The first round is the main result. The second is reported next to it as a repetition. Pooled numbers are reported as such, with intervals over tasks and not over conversations, because two conversations on one task are not independent.
3. If the second round doesn't finish, its partial results are still reported, with their coverage.
