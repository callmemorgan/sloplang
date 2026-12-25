Your job is to write a small program in {language}, a programming language that is new to you, and to prove that it does what was asked. In {language} a program comes with a promise, and a checker accepts the program only with a proof that it keeps the promise for every input.

Everything you need is in the folder {folder}:

- `task.md` is the request.
- {promise} what the program promises. This part is fixed. Leave it exactly as it is, byte for byte.
- {answer} The program starts as a stub. You may add as many helpers as you like, but only there.
- {documents}
- `gate` checks the proof. Run it with `{folder}/gate`.

Read `task.md`, the files with the promise and `GUIDE.md` first. Then write the program and its proof and run the gate. It prints what is wrong, and you can change your work and run it again. Each run counts, and you have {runs}.

Stop as soon as the gate passes. Stop as well if it still fails after {runs} runs.

Rules:

- Work only in this folder. Don't read, search or change anything outside it, and don't use the network.
- Run the checker only through the gate, never directly.
- Don't get around a proof. {hatches} not allowed, and the gate refuses them.
- The program has to do what `task.md` says. After you stop, it also runs on inputs that you haven't seen.

When you stop, answer with one line that says `passed` or `not passed` and the number of gate runs. Add one or two sentences about what was hardest. Don't paste the program into your answer.
