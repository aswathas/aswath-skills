#!/usr/bin/env python3
"""
The turn guard: a critic that stops a turn from sprawling, in any harness.

It counts the tool calls in the current turn and denies the ones that are pure
waste - an exact repeat of an earlier call in the same turn, or read-only
exploration past the turn's read budget. It counts, it does not judge the task.

Events it understands:
  a prompt event  a new user turn starts: reset the counters, log the last turn
  a tool event    a tool is about to run: count it, deny it if it is waste

The deny is written the way each harness reads it:
  claude, minimax  stdout JSON with permissionDecision deny, exit 0
  gemini           stderr reason, exit 2
  cursor           stdout JSON with permission deny, exit 0

Usage:
    turn-guard.py [harness]      harness is claude, minimax, gemini or cursor
"""

import json
import os
import sys
import time

try:
    import fcntl
except ImportError:
    fcntl = None
try:
    import msvcrt
except ImportError:
    msvcrt = None

READ_BUDGET = int(os.environ.get("TURN_GUARD_READ_BUDGET", "20"))
REPEAT_DENIES = int(os.environ.get("TURN_GUARD_REPEAT_DENIES", "5"))
BUDGET_DENIES = int(os.environ.get("TURN_GUARD_BUDGET_DENIES", "3"))
# a harness that has no prompt event still starts a new turn after a silence
IDLE_SECONDS = int(os.environ.get("TURN_GUARD_IDLE_SECONDS", "300"))
HOME = os.path.expanduser("~")
STATE = os.path.join(HOME, ".claude", "turn-guard-state.json")
LEDGER = os.path.join(HOME, ".claude", "turn-guard-ledger.jsonl")

# read-only tools, under every name the harnesses use for them
EXPLORE_TOOLS = {
    "read", "view", "read_file", "readmanyfiles", "grep", "glob", "search",
    "search_file_content", "list", "ls", "webfetch", "websearch", "web_search",
    "notebookread", "notebook_read",
}

# a shell call that only looks at things
EXPLORE_COMMANDS = {
    "ls", "dir", "tree", "cat", "type", "head", "tail", "wc", "stat", "find",
    "grep", "rg", "fd",
}


def read_payload():
    raw = sys.stdin.read()
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def conversation_of(payload):
    for field in ("conversation_id", "session_id", "sessionId", "conversationId"):
        value = payload.get(field)
        if value:
            return str(value)
    return "default"


def read_state():
    try:
        with open(STATE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def write_state(data):
    """Keep the state file small: drop conversations that went quiet."""
    try:
        cutoff = time.time() - max(IDLE_SECONDS * 20, 3600)
        for key in list(data):
            entry = data[key] or {}
            last = entry.get("at")
            if last and float(last) < cutoff:
                del data[key]
    except (TypeError, ValueError):
        pass
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with open(STATE, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
    except OSError:
        pass


def lock():
    """A cross-process lock. Parallel tool calls would otherwise each read
    the counters, add one, and write back - losing every other count."""
    path = STATE + ".lock"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        handle = open(path, "a+")
    except OSError:
        return None
    try:
        if msvcrt is not None:
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        elif fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
    except (OSError, ValueError):
        return handle
    return handle


def unlock(handle):
    if handle is None:
        return
    try:
        if msvcrt is not None:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        elif fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except (OSError, ValueError):
        pass
    try:
        handle.close()
    except OSError:
        pass


def ledger(entry):
    try:
        os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
        with open(LEDGER, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")
    except OSError:
        pass


CRITIC = (
    "Turn critic: answer the question that was asked, at the size it was asked. "
    "Plan once, then act. Do not re-read a file you already read, do not explore a "
    "directory you already listed, and do not verify what you just verified. When "
    "you have enough to answer, answer. If something is still missing, say so in "
    "one line and stop."
)


def allow(harness, prompt=False):
    """Say nothing wrong. Cursor blocks on output it cannot read, Gemini
    parses stdout as JSON, so both get an explicit answer on a tool event.
    A prompt event carries no decision field, so it stays silent."""
    if prompt:
        if harness in ("claude", "minimax"):
            print(json.dumps({
                "hookSpecificOutput": {
                    "hookEventName": "UserPromptSubmit",
                    "additionalContext": CRITIC,
                }
            }))
        return
    if harness == "cursor":
        print(json.dumps({"permission": "allow"}))
    elif harness == "gemini":
        print("{}")


def block(reason, harness):
    """Deny the call, in the shape this harness reads."""
    if harness == "gemini":
        sys.stderr.write(reason + "\n")
        sys.exit(2)
    if harness == "cursor":
        print(json.dumps({
            "permission": "deny",
            "user_message": reason,
            "agent_message": reason,
        }))
        sys.exit(0)
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }))
    sys.exit(0)


def tool_of(payload):
    name = payload.get("tool_name") or payload.get("toolName") or ""
    tool_input = payload.get("tool_input") or payload.get("toolInput") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}
    if not name and payload.get("command"):
        name = "Shell"
    return str(name), tool_input


def is_explore(name, tool_input):
    low = str(name or "").lower()
    if low in EXPLORE_TOOLS:
        return True
    command = tool_input.get("command") or ""
    if not command:
        return False
    if low in ("shell", "bash", "run_shell_command"):
        first = str(command).strip().lstrip("& ").split()
        first = first[0].split("/")[-1] if first else ""
        return first.lower() in EXPLORE_COMMANDS
    return False


def main():
    harness = sys.argv[1] if len(sys.argv) > 1 else "claude"
    payload = read_payload()
    conversation = conversation_of(payload)
    name, tool_input = tool_of(payload)

    handle = lock()
    try:
        state = read_state()
        entry = state.get(conversation) or {"explores": 0, "calls": 0, "denies": 0,
                                           "signatures": {}}
        now = time.time()
        last = entry.get("at")
        if last and IDLE_SECONDS and now - float(last) > IDLE_SECONDS:
            entry = {"explores": 0, "calls": 0, "denies": 0, "signatures": {}}

        if not name:
            # a prompt event: the turn is over, log it and start fresh
            if entry.get("calls"):
                ledger({
                    "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "conversation": conversation,
                    "calls": entry.get("calls"),
                    "explores": entry.get("explores"),
                })
            state.pop(conversation, None)
            write_state(state)
            decision = None
        else:
            signature = name + "|" + json.dumps(tool_input, sort_keys=True)[:2000]
            signatures = entry.get("signatures") or {}
            repeats = int(signatures.get(signature) or 0)
            explore = is_explore(name, tool_input)
            explores = int(entry.get("explores") or 0)
            denies = int(entry.get("denies") or 0)

            if repeats >= REPEAT_DENIES:
                decision = (
                    "Turn guard: this exact %s call already ran %d times in this turn with the "
                    "same arguments. Do not run it again. Use what it returned, or say in one "
                    "line what is still missing." % (name, repeats))
            elif explore and explores >= READ_BUDGET and denies < BUDGET_DENIES:
                denies += 1
                decision = (
                    "Turn guard: %d read-only calls already in this turn (budget %d, denial %d of "
                    "%d). Stop exploring. Answer the user now with what you have, and say in one "
                    "line what is still missing."
                    % (explores, READ_BUDGET, denies, BUDGET_DENIES))
            else:
                decision = None

            # count the call either way, so a denied call still shows as waste
            signatures[signature] = repeats + 1
            entry["signatures"] = signatures
            entry["calls"] = int(entry.get("calls") or 0) + 1
            entry["at"] = time.time()
            entry["denies"] = denies
            if explore:
                entry["explores"] = explores + 1
            state[conversation] = entry
            write_state(state)
    finally:
        unlock(handle)

    if decision:
        block(decision, harness)
    if not name:
        allow(harness, prompt=True)
        return 0
    allow(harness)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        sys.exit(0)
