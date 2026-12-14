# Sloplang roadmap

These proposals build on the [language design](language.md). Neither is implemented in the native compiler yet. See the [build order](lab.md#build-order) for the verification work.

## TypeScript

- Explore structural typing for read-only records. A function that reads a name should accept a larger record with a compatible name field.
- Explore narrowing by tag. After testing a reply's tag, only the fields belonging to that kind of reply should be available.
- Check that the compiler rejects access to the wrong field and that passing a larger record preserves ownership without hidden copies.

## Erlang

- Explore lightweight isolated processes, typed mailboxes and supervision trees as an optional library built on the proposed owned tasks.
- Send owned messages only. A scoped loan must never enter a mailbox.
- Test that a supervisor can restart a failed worker while its sibling keeps running. Define what happens to queued messages and put a limit on restarts.

## First experiment together

Have a worker reply with either a value or an error. Check that the caller can read the value only after establishing success. Then crash the worker before it replies. The supervisor should restart it without automatically repeating any side effects of the original request.

## Other influences

| Inspiration | What to explore |
| --- | --- |
| Rust | Ownership, borrowing and memory safety |
| C++ and Carbon | Native performance and predictable costs |
| Haskell | Pure functions and type classes |
| F# | Pipelines and computation expressions |
| Hylo | Mutable value semantics and scoped borrowing |
| ML family | Local type inference |

Python remains our comparison for concision. Dafny and Verus inform the verification experiments. C11 is the current compilation target.
