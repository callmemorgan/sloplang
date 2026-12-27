# Upgrade from Slop 0.2.0 to 0.3.0

In a fresh Slop checkout, run `make ready`. Replace `path/to/project` with the directory you want to check.

```sh
./slop migrate --from 0.2.0 --to 0.3.0 path/to/project
```

With an installed toolchain, run `slop migrate --from 0.2.0 --to 0.3.0` inside your project directory. This release only flags places to review. Even `--apply` leaves your files untouched. Add `--json` for byte ranges. With `--check`, the command exits with status 1 if it finds any notes, even after you have reviewed them.

## Give each staged file one owner

Handle the `Result` from `std.fs.create_new`. If it succeeds, every path must call `finish_new` to publish the file, call `cancel_new` to discard it, or transfer ownership. Once the file is closed or transferred, stop using the old name.

Keep calling `write_chunk(file,data)`. Its first parameter is now `in file:NewFile`, so it borrows the file. Use `in file:NewFile` for helpers that only write, and `file:NewFile` for helpers that take ownership.

Using `?` on a write can return before you close the file. This example calls `cancel_new` if the write fails.

```slop
use std.fs.{create_new,write_chunk,finish_new,cancel_new}

fn main()->usize = match create_new("report.txt") {
  Err(e) => 1,
  Ok(file) => match write_chunk(file,"done\n") {
    Ok => match finish_new(file) { Ok => 0, Err(e) => 1 },
    Err(e) => match cancel_new(file) { Ok => 1, Err(c) => 2 }
  }
}
```

If `finish_new` returns `Err(CreationUnknown(e))`, check the destination before retrying. Then re-run your project's checks and tests.

## Review recursion and proof results

- `@decreases` flags functions with a termination measure. Keep the measure. Linux and macOS now check the thread's remaining stack space on recursive calls. Native proofs assume enough stack space, and WASI still limits active calls to 128.
- `@contract` flags functions with `requires` or `ensures`. If a generated input contradicts a proof, `slop receipt` marks the proof check as failed and gives the function a `contradiction` verdict. Investigate that input before relying on the proof.

## Reproduce the API diff

Compare public standard library signatures and CLI options in a Git checkout with the `v0.2.0` tag and a built compiler.

```sh
python3 -I -S tools/api_diff.py git-diff --from v0.2.0 --to HEAD
```
