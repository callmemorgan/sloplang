# Upgrade from Slop 0.4.0 to 0.5.0

In a fresh Slop checkout, run `make ready` to build `build/slopc` and `build/slop-verify`, then scan your project (replacing `path/to/project` with your directory):

```sh
./slop migrate --from 0.4.0 --to 0.5.0 path/to/project
```

If you have an installed toolchain, run `slop migrate --from 0.4.0 --to 0.5.0` inside your project directory. Upgrading from an earlier release? Pass `--from 0.2.0 --to 0.5.0` or `--from 0.3.0 --to 0.5.0` to run the rule sets in order. These rules only flag places to review—even `--apply` leaves your files untouched. Pass `--json` for byte ranges, or `--check` to exit with status 1 if any notes remain.

## Relock packages that have their own `slop.packages`

In `v0.5.0`, packages can declare their own dependencies in a nested `slop.packages` file, and `package_digest` now covers those dependency names and digests.

- Packages without a `slop.packages` file (or with an empty manifest) keep the exact same digest as in `v0.4.0`.
- If a locked package already has a `slop.packages` with entries (which `v0.4.0` ignored), run `slop pkg check` to see the updated digest, then run `slop pkg lock` bottom-up to relock it.
- Importing a transitive package that is not declared in the importing project's or package's own `slop.packages` now fails with `package_undeclared`.

## Native-kernel checks on libraries, Wasm, and certificate rechecks

`slop lib`, ordinary `slop wasm` builds and rechecks, and `slop certify --recheck` now verify fresh source proofs with `build/slop-verify`, just like `slop check` and `slop build`. Make sure `build/slop-verify` is built (`make ready`) and recheck your libraries and saved certificates.

## Borrow owned map values in place

You no longer need to `remove` an owned value from a `std.map.Map` just to inspect or update it. Call `find` or `find_by` to get the entry slot, then read or mutate `m.entries[slot].value` directly:

```slop
use std.map.{empty,put,find}
use std.option.{Option}

fn main()->usize = {
  let mut m=empty[Bytes,Vec[usize]]()
  let mut ids=Vec[usize]()
  ids.push(17)
  put(mut m,"ids",move(ids))
  match find(m,"ids") {
    Some(slot) => {
      m.entries[slot].value.push(23)
      m.entries[slot].value.len
    },
    None => 0
  }
}
```

## Reproduce the API diff

In a Git checkout with the `v0.4.0` tag and a built compiler, you can compare public standard library signatures and CLI options with:

```sh
python3 -I -S tools/api_diff.py git-diff --from v0.4.0 --to HEAD
```

## Earlier: upgrade from Slop 0.3.0 to 0.4.0

In a fresh Slop checkout, run `make ready` to build both `build/slopc` and `build/slop-verify`, then scan your project (replacing `path/to/project` with your directory):

```sh
./slop migrate --from 0.3.0 --to 0.4.0 path/to/project
```

With an installed toolchain, run `slop migrate --from 0.3.0 --to 0.4.0` inside your project directory. If you are upgrading from `0.2.0`, pass `--from 0.2.0 --to 0.4.0` to run both rule sets in order. These rules only flag places to review—even `--apply` leaves your files untouched. Pass `--json` for byte ranges, or `--check` to exit with status 1 if any notes remain.

### Python 3.12+ and the native proof kernel

- Verification and developer tools now require **Python 3.12 or later** (up from 3.11+). Run `slop doctor` to check your Python, Z3, C compiler, `slopc`, `slop-verify`, and pass-cache setup.
- `slop check`, `slop build`, and `slop verify` now check proof certificates with `build/slop-verify` by default instead of trusting Z3 alone. The shared proof cache version moved to `sloplang/v2`, so older Z3-only cache entries are skipped automatically. If a contract that used to rely on Z3 alone hits bounded certificate search limits, simplify the step or add a lemma.

### Update `std.map` calls for owned values

`std.map.Map[K:Copy, V]` can now hold owned values (`Vec`, `ByteVec`, and owning records or unions), while keys stay `K:Copy`. Because `lookup`, `lookup_by`, and `entry_at` return a copy of the stored value, they now require `V:Copy`. To take an owned value out of a map, call `remove` or `remove_by`.

```slop
use std.map.{empty,put,remove}
use std.option.{Option}

fn main()->usize = {
  let mut m=empty[Bytes,Vec[usize]]()
  let mut ids=Vec[usize]()
  ids.push(17)
  put(mut m,"ids",move(ids))
  match remove(mut m,"ids") {
    Some(got) => got.len,
    None => 0
  }
}
```

## Earlier: upgrade from Slop 0.2.0 to 0.3.0

In a fresh Slop checkout, run `make ready`. Replace `path/to/project` with the directory you want to check.

```sh
./slop migrate --from 0.2.0 --to 0.3.0 path/to/project
```

With an installed toolchain, run `slop migrate --from 0.2.0 --to 0.3.0` inside your project directory. This release only flags places to review. Even `--apply` leaves your files untouched. Add `--json` for byte ranges. With `--check`, the command exits with status 1 if it finds any notes, even after you have reviewed them.

### Give each staged file one owner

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

### Review recursion and proof results

- `@decreases` flags functions with a termination measure. Keep the measure. Linux and macOS now check the thread's remaining stack space on recursive calls. Native proofs assume enough stack space, and WASI still limits active calls to 128.
- `@contract` flags functions with `requires` or `ensures`. If a generated input contradicts a proof, `slop receipt` marks the proof check as failed and gives the function a `contradiction` verdict. Investigate that input before relying on the proof.
