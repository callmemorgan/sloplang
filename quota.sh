#!/bin/sh
# Use the caller's existing provider logins. Never start a model conversation.
set -eu
root=${0%/*}
if [ "$root" = "$0" ]; then root=.; fi
exec python3 -I "$root/tools/quota.py" "$@"
