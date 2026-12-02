---
name: aswath-works-done
description: Use when work finished and it should be remembered — a feature shipped, a decision made, a mistake worth not repeating. Appends a short dated entry to the user's personal diary (an Obsidian vault synced to a private GitHub repo) and pushes it, so the record exists outside any single agent's context.
---

# aswath-works-done

The personal diary. One Markdown file per day, kept in the user's Obsidian vault,
pushed to a private repo.

**This is not the same thing as the other two record systems.** Pick the right one:

| When | Skill |
|---|---|
| What happened today, in the user's own words | **this one** |
| Per-project audit trail for a repo's `docs/` | `aswath-chronicle` |
| Run/artifact ledger with sha256 and delivery status | `aswath-record` |

If the user says "log this", "note that down", "add it to my diary", or asks what
was done this week, this is the skill.

## Location

```
C:\Users\ADMIN\Documents\Aswaths Notes\works-done\
```

It sits inside the Obsidian vault `Aswaths Notes`, and is its own git repo
(`aswathas/works-done`, private). Obsidian indexes it with no plugins, and one
folder cannot drift from itself, so there is no separate sync step.

## Commands

```powershell
$py = "C:\Users\ADMIN\Projects\cli-anything-linkedin\agent-harness\.venv\Scripts\python.exe"
$w  = "C:\Users\ADMIN\.local\bin\worksdone.py"
```

| Command | Effect |
|---|---|
| `$py $w shipped "text"` | append to today's `## Shipped` |
| `$py $w decided "text"` | append to `## Decided` |
| `$py $w learned "text"` | append to `## Learned` |
| `$py $w next "text"` | append an unchecked box |
| `$py $w done "text"` | tick a matching Next item |
| `$py $w decision "title"` | new note in `decisions/` (why / rejected / cost / objection) |
| `$py $w project "name"` | new note in `projects/` |
| `$py $w index` | rebuild `MOC.md` |
| `$py $w sync` | rebuild index, commit, push |
| `$py $w stats` | counts per section, first and latest day |
| `$py $w entry` | print today's path, creating it if absent |

`sync` is the commit step. `shipped`/`decided`/`learned`/`next` only write to disk,
so several appends in one session become a single commit at the end.

## The entry shape

```markdown
---
title: 2026-12-02
date: 2026-12-02
tags: [works-done]
projects: []
---

# 2026-12-02

## Shipped

- what now exists, with a link or a number

## Decided

- the choice, and what it cost

## Learned

- the thing I did not know yesterday

## Next

- [ ] the next concrete step
```

## Rules

1. **Short beats complete.** One line per item. If it needs a paragraph it belongs
   in `decisions/`, not the diary.
2. **Concrete.** A URL, a commit, a command, a number. "Improved things" is not an entry.
3. **Decided must state the cost.** A choice with no cost was not a decision.
   `templates/decision.md` enforces this; the diary line should hint at it.
4. **Never invent.** Write only what actually happened in the session. If a step
   failed, that is a `Learned`, not a hidden line.
5. **Never rewrite history.** Correct a past entry by appending a new one. The git
   history is the record of what was believed when.
6. **Empty sections stay empty.** Do not pad. A day with two real lines is a good day.
7. **Do not log secrets**, tokens, or anything from `~/.agents/secrets/`.

## Wikilinks

`projects:` in the front matter and any link uses `[[note-name]]`, never a path.
The note names are `YYYY-MM-DD` for days and `<date>-<slug>` for decisions and
projects. Obsidian resolves them; on GitHub they still read as names.

## When to log

At the end of a session where something was built, fixed, or decided. Also when the
user asks "what did I do this week" — read `MOC.md` and the recent entries under
`2026/MM-Month/` rather than guessing from context.

Do not log on trivial exchanges, and do not log the same fact twice. Check the
current entry first: `$py $w entry` prints the path.

## Self-check

```powershell
& $py $w stats
```

Reports days logged and a count per section. If `days logged` did not increase after
a session that shipped something, the log was skipped.

## Related

- `aswath-chronicle` — per-project audit trail in `docs/`
- `aswath-record` — run and artifact ledger
- `aswath-commit-discipline` — the repo's commits carry a written reason
