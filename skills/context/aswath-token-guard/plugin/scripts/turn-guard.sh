#!/bin/sh
# POSIX wrapper for the shared turn guard. The runtime calls this; it forwards
# the payload to the Python guard and passes stdout through, because stdout is
# how the guard denies a tool call.
harness="${1:-minimax}"
script="$HOME/.agents/skills-active/aswath-token-guard/plugin/scripts/turn-guard.py"
payload="$(mktemp)"
cat > "$payload"

py=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    if "$candidate" -c 'import sys; sys.stdout.write("ok")' 2>/dev/null | grep -q ok; then
      py="$candidate"
      break
    fi
  fi
done

if [ -n "$py" ]; then
  "$py" "$script" "$harness" < "$payload" 2>/dev/null || true
fi
rm -f "$payload"
exit 0
