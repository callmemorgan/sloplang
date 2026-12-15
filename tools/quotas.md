# Check model quotas

Run `./quota.sh` to check Claude, Codex, Antigravity (`agy`), Muse, OpenCode Go and Kimi at the same time. The script reads from your installed clients without starting a model turn. It runs locally on POSIX systems with Python 3.11+ and your existing logins.

```sh
./quota.sh
./quota.sh --json codex muse
./quota.sh --strict
./quota.sh --timeout 20
```

The table shows the percentage **left** in each window. Reset times are in UTC. By default, the script prints what it can find. With `--strict` it exits with code 1 if a queried meter is unknown, stale, partial, limited or blocked. The default deadline is 12 seconds per provider.

- Claude reads shared windows from an account-matched local cache and uses the optional installed `claude-statusline quota` command for model-specific usage. A current model window can appear alongside a missing shared window.
- Codex reads account rate limits through its local app server. Antigravity and Muse use their `usage --json` commands. Muse may show no meter until after a real session.
- OpenCode reports the Go allowance. Kimi starts its official client on a temporary authenticated loopback port for the read. The script cleans up the process group afterward.

Cached readings older than 30 minutes are marked stale. A missing meter is unknown and does not mean a quota has run out. Check that the corresponding client is installed, signed in and supports the usage command.

The [reader](quota.py) prints only sanitized fields. It does not start model sessions, schedule work, enable overages or decide which provider to use. Run `python3 -m unittest tools.test_quota` to exercise it with offline test clients.
