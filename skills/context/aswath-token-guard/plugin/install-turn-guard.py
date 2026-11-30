#!/usr/bin/env python3
"""
Wire the turn guard (the critic) into every harness on this machine.

The guard is one script, `turn-guard.py`. It reads the hook payload each
harness sends, counts the tool calls in the current turn, and denies the two
kinds of waste: an exact repeat of an earlier call in the same turn, and
read-only exploration past the turn's read budget. On a prompt event it resets
the counters and injects one line of critic advice.

Harnesses wired:
  claude   ~/.claude/settings.json      PreToolUse + UserPromptSubmit
  minimax  ~/.minimax/hooks.json        PreToolUse + UserPromptSubmit
  gemini   ~/.gemini/settings.json      BeforeTool + BeforeAgent
  cursor   ~/.cursor/hooks.json         beforeShellExecution + beforeMCPExecution
                                          + beforeSubmitPrompt

Usage:
    python install-turn-guard.py            wire every harness
    python install-turn-guard.py --dry-run  print what would change
    python install-turn-guard.py --uninstall remove the wiring
"""

import argparse
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def guard_path():
    """The installed skill path, so the wiring survives a moved worktree."""
    installed = os.path.expanduser("~/.agents/skills/aswath-token-guard/plugin/scripts/turn-guard.py")
    if os.path.isfile(installed):
        return installed
    return os.path.join(HERE, "scripts", "turn-guard.py")


GUARD = guard_path()
GUARD_POSIX = GUARD.replace("\\", "/")


def load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def save(path, data):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)


def is_guard(entry):
    return "turn-guard" in json.dumps(entry)


def strip(groups):
    """Drop the guard's own entries, leave every other hook alone."""
    out = []
    for group in groups:
        if "hooks" in group:
            kept = [h for h in group.get("hooks", []) if not is_guard(h)]
            if kept:
                item = dict(group)
                item["hooks"] = kept
                out.append(item)
        elif not is_guard(group):
            out.append(group)
    return out


def claude_cmd():
    return 'python "%s" claude' % GUARD_POSIX


def minimax_cmd():
    shell = os.path.expanduser("~/.minimax/turn-guard.sh")
    ps1 = os.path.expanduser("~/.minimax/turn-guard.ps1")
    return {
        "type": "command",
        "name": "Turn guard: stop runaway tool calls",
        "command": 'sh "%s" minimax' % shell.replace("\\", "/"),
        "commandWindows": (
            "powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass "
            '-File "%s" minimax' % ps1
        ),
        "timeout": 5,
    }


def gemini_cmd():
    return 'python "%s" gemini' % GUARD_POSIX


def cursor_cmd():
    return 'python "%s" cursor' % GUARD_POSIX


def plan(home):
    """(path, event, group) for every hook slot the guard occupies."""
    return [
        (os.path.join(home, ".claude", "settings.json"), "PreToolUse",
         {"matcher": "*", "hooks": [{"type": "command", "command": claude_cmd(), "timeout": 10}]}),
        (os.path.join(home, ".claude", "settings.json"), "UserPromptSubmit",
         {"hooks": [{"type": "command", "command": claude_cmd(), "timeout": 10}]}),
        (os.path.join(home, ".minimax", "hooks.json"), "PreToolUse",
         {"matcher": "*", "hooks": [minimax_cmd()]}),
        (os.path.join(home, ".minimax", "hooks.json"), "UserPromptSubmit",
         {"hooks": [minimax_cmd()]}),
        (os.path.join(home, ".gemini", "settings.json"), "BeforeTool",
         {"matcher": "*", "hooks": [{"type": "command", "command": gemini_cmd(), "timeout": 10}]}),
        (os.path.join(home, ".gemini", "settings.json"), "BeforeAgent",
         {"hooks": [{"type": "command", "command": gemini_cmd(), "timeout": 10}]}),
        (os.path.join(home, ".cursor", "hooks.json"), "beforeShellExecution",
         {"command": cursor_cmd(), "timeout": 10}),
        (os.path.join(home, ".cursor", "hooks.json"), "beforeMCPExecution",
         {"command": cursor_cmd(), "timeout": 10}),
        (os.path.join(home, ".cursor", "hooks.json"), "beforeSubmitPrompt",
         {"command": cursor_cmd(), "timeout": 10}),
    ]


def copy_wrappers(home, dry_run=False):
    """The MiniMax runtime needs a shell wrapper; ship it next to the hooks."""
    scripts = os.path.join(HERE, "scripts")
    target = os.path.join(home, ".minimax")
    for name in ("turn-guard.sh", "turn-guard.ps1"):
        source = os.path.join(scripts, name)
        if not os.path.isfile(source):
            continue
        destination = os.path.join(target, name)
        if os.path.isfile(destination) and \
                os.path.getmtime(destination) >= os.path.getmtime(source):
            continue
        if not dry_run:
            os.makedirs(target, exist_ok=True)
            shutil.copyfile(source, destination)
        print("%s %s" % ("would copy" if dry_run else "copied", destination))
    return True


def apply(home, uninstall=False, dry_run=False):
    changed = []
    if not uninstall:
        copy_wrappers(home, dry_run=dry_run)
    for path, event, group in plan(home):
        if not os.path.isfile(path):
            continue
        data = load(path)
        hooks = data.setdefault("hooks", {})
        # Cursor keeps a flat list per event; the others keep groups.
        flat = event in ("beforeShellExecution", "beforeMCPExecution",
                         "beforeSubmitPrompt")
        before = json.dumps(hooks.get(event, []), sort_keys=True)
        current = hooks.get(event, [])
        cleaned = strip(current)
        if flat:
            cleaned = [g for g in cleaned if not is_guard(g)]
            if uninstall:
                new = cleaned
            else:
                new = cleaned + [group]
        else:
            if uninstall:
                new = cleaned
            else:
                new = cleaned + [group]
        if json.dumps(new, sort_keys=True) != before:
            changed.append((path, event))
            if not dry_run:
                hooks[event] = new
                save(path, data)
    return changed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--uninstall", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--home", default=os.path.expanduser("~"))
    args = parser.parse_args()

    if not os.path.isfile(GUARD):
        print("missing guard script: %s" % GUARD, file=sys.stderr)
        return 1

    changed = apply(args.home, uninstall=args.uninstall, dry_run=args.dry_run)
    for path, event in changed:
        verb = "would change" if args.dry_run else "changed"
        print("%s %s  [%s]" % (verb, path, event))
    if not changed:
        print("nothing to change")
    return 0


if __name__ == "__main__":
    sys.exit(main())
