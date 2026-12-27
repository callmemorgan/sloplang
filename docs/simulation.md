# Testing, fuzzing, and simulation

When a program relies on the clock, disks, networks, or language features outside the verifier, Slop gives you other ways to test it: you can fuzz contracts, swap in fake services, simulate crashes and power cuts, hunt for network faults, and check whether concurrent client answers are linearizable.

[Language guide](../GUIDE.md) · [Test runner](../tools/testing.md) · [Coverage](../tools/cover.md) · [Verification guide](verification.md)

[Fuzz contracts](#test-a-contract-on-generated-inputs) · [Replace services](#replace-a-service-in-a-test) · [Simulate crashes](#crash-a-program-in-a-test) · [Simulate networks](#test-programs-that-talk-to-each-other) · [Check linearizability](#check-what-several-clients-were-told)

## Test a contract on generated inputs

The verifier doesn't support every language feature yet. For example, `./slop check` rejects [this program](../examples/cheapest.slop) because it can't handle a vector of records. Even so, you can still test the contract on its `cheapest` function, which finds the cheapest item in a list.

```sh
./slop fuzz examples/cheapest.slop
```

```text
cheapest: no failure in 1,000 different inputs. This is a test, not a proof.
```

Slop generates inputs that satisfy the `requires` clause, runs the compiled function on each one, and checks the `ensures` clauses on the result. To see a failure in action, copy the file and change the loop so it skips an item:

```sh
sed 's/in 1\.\./in 2../' examples/cheapest.slop > build/cheapest.slop
./slop fuzz build/cheapest.slop
```

```text
cheapest: FAILED after 2 inputs
  this ensures clause is false
    ensures out<items.len && items[out].price<=budget
    build/cheapest.slop:8:3
  items  = [Item("", 1), Item("", 0)]
  budget = 0
  out    = 0
  Run this input again:
    ./slop fuzz build/cheapest.slop cheapest --input '{"items":[{"name":"","price":1},{"name":"","price":0}],"budget":0}'
```

The first failing input is often long, so Slop shrinks it to a simpler one that still meets `requires` and breaks the same clause. The last line of the output gives you a command to replay just that input, which makes it easy to verify a fix.

By default, `fuzz` tests every function in the file that has a contract. You can pass one or more names to focus on specific functions—such as `cheapest`, or `first[u8]` for a generic function. Use `--runs 10000` for a longer search, or `--seed 2` to try a different set of inputs. If a function has at most 4,096 possible inputs, Slop tests all of them exhaustively.

A function also fails if it hits a runtime error (such as an overflow), or if a contract clause isn't meaningful for an input (such as `xs[0]` on an empty list). An input that runs for more than a second or uses too much memory counts as neither a pass nor a failure, and the report shows one example if that happens. You can adjust the time limit with `--timeout MS`.

Random inputs should never touch your files. If a function can use files, other programs, the clock, environment variables, or the program's arguments, Slop refuses to fuzz it and prints `NOT TESTED` (it does the same for types it can't generate). The exit status is 0 if nothing failed, 1 if a test failed, and 2 if any function couldn't be tested. Pass `--json` to print a report with `"proof": false`. For more details, see [how the tests work](../tools/testing.md#test-contracts-on-generated-inputs).

To see proofs, tests, and generated inputs together in one report, run `./slop receipt FILE --suite tests.tsv`. The [receipt](../tools/receipt.md) also lists anything that wasn't checked.

Before you commit or merge an edit, run `./slop changes`. It [compares your files with the last commit](../tools/changes.md) and reports every function that can do more than before, every contract that changed or got weaker (along with an example), and every proof that no longer works. In CI, `./slop changes origin/main...HEAD --strict` fails if it finds a regression. `--strict` always requires a base revision so an agent can't slip a weaker promise past it by committing first.

To see mistakes, types, and effects while you type, [connect your editor](../tools/lsp.md) with `./slop lsp`.

If you work with a coding agent, [add the MCP server](../tools/mcp.md) so the agent can run these tools directly and check an edit before saving it.

## Replace a service in a test

Functions that read the clock or write to disk are hard to test: the output changes over time, and you can't fill up a real disk just to see how your code handles errors. Instead, pass those services in as parameters. For example, [this function](../examples/logbook/sign.slop) adds a line to a logbook:

```slop
pub fn sign[F](files:F,path name:Bytes,now:Clock,fetch:Load[F],store:Save[F])->Result[Unit,SignError] = {
```

In production, [the program](../examples/logbook.slop) passes the real clock and disk:

```slop
sign(Disk(""),arg(0),arg(1),|| unix_seconds(),load,save)
```

[The test](../examples/logbook_test.slop) passes a fixed clock and in-memory files instead. Before the third entry, it calls `refuse_save(files,0,28)` to make the next save fail with system error 28 (disk full).

```sh
./slop run --no-verify --root . examples/logbook_test.slop
```

```text
signed
signed
not signed
1700000000 Ada
1700000060 Grace
```

The third save fails, and the first two lines survive. [`std.files`](../std/files.slop) provides both disk and in-memory files.

| Name | Purpose |
| --- | --- |
| `Load[F]`, `Save[F]` | The types of the two operations. `F` is `Disk`, `Memory`, or the [simulated computer](#crash-a-program-in-a-test) `Sim`. |
| `Now[F]` | The type of a clock that takes the files as its argument. A simulated computer needs this. For the real clock, pass `\|disk\| unix_seconds()`. |
| `Disk`, `load`, `save` | Files in a folder on disk. `Disk("")` uses each path as-is. `save` calls [`replace_durable`](../bootstrap/README.md#durable-file-replacement), which works on Linux and macOS. |
| `memory`, `load_memory`, `save_memory` | Files in memory. There are no folders, so a path is just a name—any non-empty name works, even one a disk would refuse. |
| `refuse_save(files,after,code)` | After `after` more saves, the next one fails and leaves the old contents unchanged. A new call replaces the previous plan. |
| `doubt_save(files,after,code)` | Like `refuse_save`, except the new contents are already visible. The caller gets `DurabilityUnknown`, just as it can on disk. |

If you omit the effect list on a function like this, each call only inherits the effects of the functions you pass in. With these in-memory replacements, the test can't touch the real clock or disk, which means [`./slop test`](../tools/testing.md#skip-unchanged-tests) can safely skip it until something changes.

## Crash a program in a test

A program that saves its progress can crash at any moment—and the power can go out just as unexpectedly. When it starts back up, will it lose work or repeat something it shouldn't? [`std.sim`](../std/sim.slop) lets you test for this by simulating a computer in memory with files, a clock, and crashes.

[This function](../examples/jobs/run.slop) runs a list of jobs and records when each one starts and finishes so it can pick up where it left off after a crash. Jobs marked unsafe—such as sending mail—must never start twice. While [the program](../examples/jobs.slop) runs real shell commands and keeps its record on disk, a test can pass a simulated computer instead. In this example, the list contains a safe job (`build`) and an unsafe job (`send mail`):

```slop
fn perform(s:Sim,name:Bytes)->Bool = work(s,name)

let s=sim(0)
crash_after(s,12)
let first=run_jobs(s,"record",list,now,perform,load_sim,save_sim)
restart(s)
let second=run_jobs(s,"record",list,now,perform,load_sim,save_sim)
print_num(times(s,"send mail"))
print_bytes(trace(s))
```

This prints `1` (because the mail was only sent once), followed by a trace of every operation. Here is the moment it crashed:

```text
8 build
9 create .slop-1.tmp
10 write .slop-1.tmp
11 write .slop-1.tmp
12 sync .slop-1.tmp
13 crash before rename to record
13 restart
14 read record
```

Each step of a save counts as one operation, and so does each job. The function can't tell that it crashed and keeps running to the end, but every operation after the crash fails without changing anything. Calling `restart` boots the simulated computer back up with whichever files survived. Because the record doesn't show that `build` finished, it runs again—which is fine for a safe job. For an unsafe job, however, the function records `unsure` instead of retrying, and the program exits with status 1 so someone can check.

To test a crash at every possible point, run the function once without faults, check `steps(s)`, and then run a fresh simulation that crashes at each step before that count. [The test](../examples/jobs_test.slop) goes further by crashing during recovery and injecting power failures, disk errors, and clock jumps. All 5,201 runs finish in about a second.

```sh
./slop run --no-verify --root . examples/jobs_test.slop
```

It prints `no job was silently lost and no unsafe job ran twice`. To see whether it catches a real bug, compare `save_sim` (which mirrors [`replace_durable`](../bootstrap/README.md#durable-file-replacement)) with `overwrite_sim` (which overwrites the old file directly, as many programs do). Swap it into a copy and let [`slop fuzz`](#test-a-contract-on-generated-inputs) look for trouble:

```sh
mkdir -p build/unsafe
cp -R examples build/unsafe
sed 's/load_sim,save_sim/load_sim,overwrite_sim/' examples/jobs_test.slop > build/unsafe/examples/jobs_test.slop
./slop fuzz build/unsafe/examples/jobs_test.slop --root build/unsafe
```

```text
survives: FAILED after 1 input
  this ensures clause is false
    ensures out==Fine
    build/unsafe/examples/jobs_test.slop:121:3
  seed     = 0
  troubles = [Error(10)]
  out      = Repeated("send mail")
```

The report ends with a command that replays this input and prints the full trace. This excerpt shows what went wrong:

```text
    10 write record
    11 write record
    12 send mail
    13 empty record: error 5
    13 restart after a power failure
    13 - lost the last change to record
```

Operations 10 and 11 wrote that the mail job had started, but nothing synced the file to disk. When the power failed, that record was lost, so the program sent the mail a second time. Because the same seed and calls always replay identically, the bug can't hide on the next run.

| Name | Purpose |
| --- | --- |
| `sim(seed)` | Creates a new simulated computer. Seed 0 introduces no faults unless you ask for them, which gives the shortest failures. Other seeds add disk errors, clock jumps, and power failures. |
| `load_sim`, `save_sim`, `overwrite_sim` | File operations for the simulated disk. Pass these where the program uses `load` and `save`. |
| `move_sim`, `remove_sim` | Rename or remove a file. Returns zero or a system error. A power failure can undo either operation until you save a file in the same folder. |
| `now`, `wait`, `set_clock` | The simulated clock, in seconds. To simulate a long break, call `wait` after `restart`. |
| `work(s,name)`, `times(s,name)` | Record an external action, such as sending mail, and count how many times it actually ran. `work` returns false after a crash. |
| `crash_after(s,n)`, `will_crash(s)` | Let `n` more operations finish, then crash. `will_crash` reports whether that crash is still pending. |
| `fail_after(s,n,code)` | Let `n` more file operations finish, then fail the next one with a system error. |
| `fill_after(s,n)` | Let `n` more file operations finish, then keep the disk full until the next restart. |
| `restart`, `cut_power`, `lose_power` | Start again after a crash. `cut_power` first discards everything that isn't synced, while `lose_power` discards a random part of it. |
| `calm` | Stop all faults so you can verify that the program finishes its work. |
| `steps`, `crashed`, `trace` | The number of operations so far, whether the computer has crashed, and the trace text. Print the trace when a check fails. |
| `place`, `peek`, `files` | Put a file on the disk, inspect one, or list them all. |
| `peek_safe` | Inspect what `cut_power` would leave behind for a file. |
| `pick(s,n)` | Pick a number below `n` using the simulation's seed. |

Write your function so it takes the simulated computer as its first argument and passes it to every service, including the clock (a callback can't capture it). Also be sure to cap every retry loop, since nothing succeeds after a crash until the computer restarts. For details, [see what the simulated disk can do](../tools/testing.md#simulate-crashes). Keep in mind that a clean run is a test, not a proof.

## Test programs that talk to each other

Suppose three computers replicate the same data so the system can survive losing one of them. The bugs that lose data usually require several things to go wrong at just the right moment: a message arrives late, one node crashes mid-save, and another is cut off from the network. [`std.sim_net`](../std/sim_net.slop) lets you recreate scenarios like these in a test. It simulates up to seven computers in memory—each with its own clock and [a disk that can crash](#crash-a-program-in-a-test)—connected by a network that can lose, delay, duplicate, and reorder messages.

[This node](../examples/replicated_log/node.slop) is part of a group that maintains a shared log. It follows [Raft](https://raft.github.io/raft.pdf) and keeps working as long as more than half of the nodes do. Just like the job runner above, its functions take their services as parameters—in a test, those are the simulated disk and network:

```slop
receive(Node(net,i),log,"log",mail.from,mail.data,save_net,send_net)
```

Slop doesn't have sockets yet, so [the real program](../examples/replicated_log.slop) uses `save` from `std.files`, reads incoming messages from standard input, and prints its replies, leaving another program to route messages from node to node.

A test function drives a single run and returns either `""` (if everything passed) or a message explaining what went wrong. It pulls events one by one and hands each to the appropriate node:

```slop
use std.sim_net.{Event,Net,Node,next_event}

fn play(net:Net)->Bytes !{alloc,state} = {
  for step in 0..usize_max() {
    match next_event(net) {
      Start(i) => { ... },      // the program of node i starts without any memory
      Tick(i) => { ... },       // its clock reaches the next multiple of 20 ms
      Message(mail) => { ... }, // mail.to gets mail.data from mail.from
      Over => { break }
    }
    // Compare the nodes here and return a text if something is wrong.
  }
  ""
}
```

The test also needs to store each node's state. Because you can't borrow a vector element as `mut`, give each node its own slot and pop its state out for each call:

```slop
let mut programs=Vec[Vec[State]]()
for i in 0..3 { programs.push(Vec[State]()) }
```

```slop
Start(i) => {
  programs[i].clear()
  programs[i].push(new_state(i))
},
Tick(i) => {
  let mut state=programs[i].pop()
  if !tick(Node(net,i),mut state,save_net,send_net) { stop_net(net,i) }
  programs[i].push(move(state))
},
```

Messages and files are plain bytes. You can build a short message with `join_bytes("have ",number_text(n))`. For larger payloads like a whole file, append the pieces to a `buffer()` with `buf_append` and extract the result with `buf_bytes`—joining piece by piece copies everything each time, which adds up when a hunt plays thousands of runs.

The compiler enforces the `!{alloc,state}` effect annotation. Because a run only uses memory, it can't depend on the time of day, real files, or external programs—which guarantees that the same seed always replays the exact same run. If a node accidentally read the real clock, the production program would still work, but the test wouldn't compile:

```text
missing effect clock (examples/replicated_log_test.slop.handle -> examples/replicated_log/node.slop.tick[std/sim_net.slop.Node] -> monotonic_ms)
```

`hunt` runs the simulation across many seeds with random faults and stops at the first failure:

```slop
let found=hunt(Setup(3,1,3000,1500),1,1500,play)
if found.wrong!="" { show(found,play) }
```

This runs seeds 1 through 1500 with three servers and one client. Each run simulates 3,000 ms of faults followed by 1,500 ms of calm so the cluster can recover. Keep your clients busy until the fault window ends—faults can strike at any moment, and a fault that hits an idle group doesn't test much.

[The full test](../examples/replicated_log_test.slop) exercises groups of one to five servers. It checks that a term never has two leaders, no committed entry changes or gets lost, no request counts twice, no answer is out of date, and everything finishes once the faults stop. In fault-free runs, every answer must arrive within 150 ms—except for the first four, which may wait until there is a leader.

```sh
./slop run --no-verify --root . examples/replicated_log_test.slop
```

Slop can't verify programs that use `std.sim_net` yet, so your own tests need `--no-verify` too. This suite runs 2,200 simulations in a second or two; aside from 100 fault-free runs, each simulation has about 20 faults and 1,600 events. When it passes, it prints `no entry was lost, changed or read too late`. To see whether it catches a subtle bug, look at startup: when a node starts, it reads its log file and immediately saves the same text back to disk. That looks wasteful—so remove it in a copy and run the test again:

```sh
mkdir -p build/unsafe
cp -R examples build/unsafe
sed 's/^  save_log(world,log,path,store)$/  Ok()/' examples/replicated_log/node.slop > build/unsafe/examples/replicated_log/node.slop
./slop run --no-verify --root build/unsafe build/unsafe/examples/replicated_log_test.slop
```

```text
a node forgets: node 0 would lose something without power
first seen with seed 3

let mut faults=Vec[Fault]()
faults.push(Fault(DiskError,1,0,0,0,5)) // at 1 ms, node 0 will have a disk error after 5 more file operations
let found=replay(Setup(3,1,3000,1500),0,faults,play)
```

Seed 3 originally had 22 faults. `hunt` dropped the ones that weren't needed and shrank the numbers in the rest as far as it could, re-running the simulation after each step to be sure it still failed. Only one disk error remains. The report continues with the trace, which ends like this:

```text
  120  node 0 may not have saved log: error 5
  120  node 0 stops
  ...
  170  node 0 starts
  170  a node forgets: node 0 would lose something without power
```

Node 0 voted for itself, but the final step of its save failed. The new file was already visible on disk, yet a power failure could still have brought back the old one. After restarting, the node read that unsynced file and relied on it. If the file had held a new entry, the node could have told the leader it had the entry and then lost it in a power cut. Saving the text again on startup makes it durable first.

To turn this failure into a regression test, import `Fault`, `What`, and `replay`, paste those three lines of code, and check that `found.wrong` is empty. (The report always calls your function `play`, so rename it if yours has another name.)

To inspect a single run, pass the number of servers and a seed. If that run fails, you'll get its simplest form:

```sh
./slop run --no-verify --root . examples/replicated_log_test.slop -- 3 5
```

| Name | Purpose |
| --- | --- |
| `Setup(servers,clients,trouble,calm)` | Configures the nodes and how long a run takes. Servers come first and can have any fault; clients only have trouble with their messages. |
| `next_event(net)` | Advance time until the next event: a program starting, a tick, a message, or the end of the run. |
| `Node(net,i)` | One simulated computer. Pass it to your program with `load_net`, `save_net`, `send_net`, and `now_net` (its clock in milliseconds). |
| `stop_net(net,i)` | Report that the program exited on its own (for example, because it couldn't save). It restarts after 50 ms. This is a no-op after a crash, so you can call it whenever a save fails. |
| `running(net,i)`, `time_net(net)`, `disk(net,i)` | Check whether a node is running, the time since the start, and a node's files. Compare what a node knows with `peek_safe(disk(net,i),path)`, which shows what a power failure can't wipe. |
| `trouble_ms(net)` | When the faults end, in milliseconds from the start. Returns 0 for a run with no fault window. |
| `hunt(setup,first,seeds,play)` | Find the first seed that fails and simplify its faults as far as possible. |
| `hunt_with(setup,first,seeds,keep,play)` | Like `hunt`, but only allows faults where `keep(fault)` is true (including in the simplified run). To test a lease that needs steady clocks, return false for `Drift`, `Forward`, and `Back`. |
| `random_faults(setup,seed)`, `shrink(setup,seed,faults,play)` | The two individual steps of `hunt` for one seed. |
| `shrink_more(found,seeds,keep,play)` | Try other seeds while removing faults. Pass the same `keep` as for `hunt_with`, or `\|f\| true` for `hunt`. This can take much longer, but it helps when timing matters. |
| `replay(setup,seed,faults,play)` | Run a single simulation with these faults. |
| `show(found,play)`, `report(found)` | Print the report, or get its text. After a runtime error, `show` re-runs the test to display the error message. |
| `remark(net,text)`, `watching(net)` | Add one or more lines to the trace (such as `node 1 leads`), and check whether a trace is being recorded. |

[See all the faults and what the simulation can't show](../tools/testing.md#simulate-a-network). As always, a run without a failure is a test, not a proof.

## Check what several clients were told

Suppose client 1 stores `old` under the key `x`. Once that write finishes, client 2 starts writing `new`, and client 3 reads `new` before client 2 even hears back. If another read starts now, can it still return `old`? With no other writes, that would mean the value went backwards.

[`std.linearize`](../std/linearize.slop) checks for contradictions like this. Record each request by calling `begin` just before a client sends it and `finish` when the answer arrives. A history is *linearizable* if each call can take effect at a single moment between its start and its answer, in an order that explains all the answers.

```slop
use std.linearize.{Outcome,begin,explain,finish,linearize,new_history,register}

fn main()->Unit = {
  let h=new_history()
  let a=begin(h,1,"x","put\told")
  finish(h,a,"ok")
  let b=begin(h,2,"x","put\tnew")
  let c=begin(h,3,"x","get")
  finish(h,c,"new")
  let d=begin(h,1,"x","get")
  finish(h,d,"old")
  finish(h,b,"ok")
  match linearize(h,register,"",100000) {
    Linearizable => print_line("every answer makes sense"),
    Violation(n) => print_bytes(explain(h,register,"",100000,n)),
    Unknown(n) => print_line("this is too hard to check")
  }
}
```

The program prints the following diagram.

```text
client 1 called get on x and got old, but x could only be new.

client 1  put old  |--|              ok
client 3  get            |--|        new
client 1  get                  |--|  old

1 other call on x doesn't explain this answer, no matter when it took effect.
```

Time runs from left to right. Client 3 already saw `new` before client 1 started reading, so no matter when client 2's write took effect, there's no valid order that explains both reads.

If a client times out, simply leave out `finish`—the checker treats that call as taking effect at any point after it starts, or never.

`linearize` spends up to `budget` steps per key, plus a few more searches of that size to pinpoint the first conflicting answer. With a tight budget, it can report a conflict while missing an earlier one. If it runs out of budget before it can either find a conflict or confirm that the answers make sense, it returns `Unknown(n)` at call `n`—treat that as a failed test. As a starting point, try 100,000 steps for a few clients making a few dozen calls per key.

`register` models a service with `get`, `put`, and `cas` (compare and swap), using tabs to separate the parts. To check another kind of service, write a function that takes its current state, a call, and the reply, and returns either the next state or `None` if the reply is wrong. Here's a simple counter that adds numbers and replies with the new total:

```slop
use std.option.{Option}

fn counter(total call:Bytes,reply:Option[Bytes])->Option[Bytes] !{alloc,state} = {
  let next=number_text(parse_num(total)+parse_num(call[4..call.len]))
  match reply {
    Some(answer) => if answer==next then Some(next) else None,
    None => Some(next)
  }
}
```

You can then call `linearize(h,counter,"0",100000)` to check calls such as `begin(h,1,"","add 5")`. When the client gets no answer, `reply` is `None`. Because the state must not depend on the answer in any other way, this approach can't model a service that picks something on its own, such as a random number.

### Read two keys at once

Suppose a single write changes `x` and `y` from `(10, 20)` to `(13, 17)`, and an overlapping read returns `(10, 17)`. Checked one key at a time, each value looks fine—the read of `x` could have come first and the read of `y` last. Together, though, that pair never existed. This is a *torn read*.

To catch torn reads, use `key_values` to check the whole map at once. Give every call the same history key (such as `"map"`) and put the actual keys inside the call text, even when a call touches only one key. Record a single `begin` and `finish` for the pair:

```slop
use std.linearize.{Outcome,begin,explain,finish,key_values,linearize,new_history}

fn main()->Unit = {
  let h=new_history()
  let first=begin(h,1,"map","put2\tx\t10\ty\t20")
  finish(h,first,"ok")
  let write=begin(h,1,"map","put2\tx\t13\ty\t17")
  let read=begin(h,2,"map","get2\tx\ty")
  finish(h,write,"ok")
  finish(h,read,"10\t17")
  match linearize(h,key_values,"",100000) {
    Linearizable => print_line("every answer makes sense"),
    Violation(n) => print_bytes(explain(h,key_values,"",100000,n)),
    Unknown(n) => print_line("this is too hard to check")
  }
}
```

The first line of the report shows both possible states.

```text
client 2 called get2 x y on map and got 10 17, but map could only be x 10 y 20 or x 13 y 17.
```

Separate fields with tabs. Keys must be nonempty, and the two keys in a pair must be different. A missing key reads as `""`, and writing `""` removes it.

| Call | Answer |
| --- | --- |
| `get KEY` | The value of `KEY` |
| `put KEY VALUE` | `ok` |
| `cas KEY OLD NEW` | `yes` if the value was `OLD` and is now `NEW`, otherwise `no` |
| `get2 K L` | Both values from the same moment, in the order requested, separated by a tab |
| `put2 K A L B` | `ok` after setting `K` to `A` and `L` to `B` together |

Pass `""` as the starting state for an empty map. For a nonempty starting map, list each key once in byte order followed by its nonempty value, with tabs separating all fields. If calls on different keys are independent, stick with `register` and give each key its own history key so the checker can search them separately.

### Compare and swap

Suppose two clients both read `red` and try to replace it at the same time: one sends `cas x red blue`, and the other sends `cas x red green`. With no other writes, only one can get `yes`. The store records each comparison and its proposed change together in a single log entry, and every node checks the current value when it applies that entry—after all earlier entries have run. Whoever goes second gets `no`. If a client misses its reply, it can retry using the same client name and request number; as long as this is still that client's latest write, it gets its original answer back even if the value is `red` again.

### Find a stale read

[This key-value store](../examples/replicated_kv/node.slop) replicates its data across several computers. Like the log above, it uses Raft and needs a majority of nodes that can exchange messages promptly. `get` and `get2` need no log entry, `put2` stores both changes in one entry, and snapshots replace old entries. Each node remembers the request number and answer for each client's last write so a retry can't apply the same change twice (though a repeated read may see a newer value). Clients use the first answer they receive and ignore later copies.

In [its test](../examples/replicated_kv_test.slop), two callers continuously get, put, and swap values, while two read-only clients each share a computer with a server. If no answer comes, they try another server, and sometimes they give up. The test plays 1,000 runs: in the 100 runs with five servers, clients mix `cas` with `get2` and `put2` and the test checks the whole map, while the other runs check each key separately. At the end of each run, the test passes the recorded calls to `linearize`.

```sh
./slop run --no-verify --root . examples/replicated_kv_test.slop
```

The test prints `every answer made sense`. To serve `get` and `get2` safely, the store uses **ReadIndex**. When a read arrives, the leader records its current term and commit index and starts a fresh round of messages. Before replying, it must still lead in that term, hear back from a majority (including itself), and apply every entry through the recorded index. A new leader also waits for its first entry in the current term to commit and take effect. Neither `get` nor `get2` adds a log entry or relies on a clock.

What happens if the leader skips that majority check? Remove it in a copy to see:

```sh
mkdir -p build/unsafe
cp -R examples build/unsafe
sed 's/ && is_confirmed(raft,read.round)//' examples/replicated_kv/raft.slop > build/unsafe/examples/replicated_kv/raft.slop
./slop run --no-verify --root build/unsafe build/unsafe/examples/replicated_kv_test.slop
```

Here are the key lines from the report.

```text
a wrong answer: client 3 called get on x and got ""
first seen with seed 45

let mut faults=Vec[Fault]()
faults.push(Fault(Alone,125,0,0,159,0)) // at 125 ms, node 0 is cut off for 159 ms
let found=replay(Setup(3,2,1500,1500),0,faults,play)

    ...
  286  client 3 called get on x and got "", but x could only be t0.2, t1.1 or t1.2.
  286
  286  client 0  put t0.2  |--|        ok
  286  client 3  get             |--|  ""
```

Node 0 led the group until it was cut off. After waiting a bit, the other two nodes chose a new leader and stored `t0.2`. Because client 3 shares a computer with node 0, it could still reach it—and node 0, still thinking it was the leader, answered with its old data.

You could make reads faster using clocks: if the other nodes promise to wait before choosing a new leader, the current leader can answer reads on its own for a while (a *lease*). The catch is that a computer that pauses or has a slow clock can break that promise. [Another test](../tools/test_replicated_kv.py) gives this store a lease and catches stale answers after a pause—which is why this store checks with the group each time instead of relying on clocks.

| Name | Purpose |
| --- | --- |
| `new_history()`, `count_calls(h)` | Create an empty history, and return the number of calls recorded in one. |
| `begin(h,client,key,call)` | Record that a client is about to send a call and return its number. Each key has its own state, so calls on different keys must not affect one another. |
| `finish(h,n,reply)` | Record that call `n` got this answer. |
| `linearize(h,model,start,budget)` | Check the history. `start` is the state of every key before its first call. |
| `Linearizable`, `Violation(n)`, `Unknown(n)` | The outcomes: the answers fit, the answers through call `n` conflict, or the budget ran out at that answer. |
| `explain(h,model,start,budget,n)` | Show the conflict through the answer to call `n`. The diagram shows up to 30 calls. |
| `describe(h,n)` | Return a one-line summary of call `n`. |
| `register` | Model for a single key holding a text value. |
| `key_values` | Model for a whole map, including [two-key operations](#read-two-keys-at-once). |

When using `linearize` inside a `std.sim_net` test, return `describe(h,n)` as the failure. Finding the few calls that matter takes extra time, so only call `explain` when `watching(net)` is true, and add the output to the trace with `remark(net,explain(h,register,"",100000,n))`.

### Replace one voter

The [key-value store](../examples/replicated_kv.slop) can also start with one spare. Give every process the same odd number of machines (from 3 to 99) and pass `--spare` on every start, keeping each machine's number and files consistent for its whole life. With five machines, for example, nodes 0 through 3 vote while node 4 follows the log without voting.

To replace node 2, send `7\treplace\t2` followed by a newline to the leader (here `7` is a client number, and each `\t` stands for one tab). A reply of `7\treplaced\t2` means the change has committed: node 4 now votes in place of node 2, while the old node can still follow the log. If the leader itself was replaced, it steps down. If you don't get a reply, simply retry. This example allows only one replacement per group, and even competing requests learn which node was actually replaced.

The change takes a single log entry. Each node uses the latest configuration in its log for elections, writes, and ReadIndex (though an uncommitted proposal can still be overwritten). Completing the change requires a majority of the new voters to communicate. With four voters, that takes three machines—and any two groups of three out of the same five share at least one machine, even if they disagree on who votes. That overlap makes the single-step switch safe. With three voters and one spare, two majorities of two might not overlap at all, which is why the program rejects that setup.
