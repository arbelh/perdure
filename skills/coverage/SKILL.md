---
name: coverage
description: Check the records against the population of sessions — how much of
  the work that ran is linked to a written record. Use when asked "how many
  sessions produced records?", "is anything undocumented?", or before trusting a
  project's records as a complete account. Reports; never accuses.
---

# Coverage — records checked against what actually ran

Reads the session index that `raw` builds, which holds Claude Code sessions
only. Outside Claude Code, `/perdure:<name>` means the `<name>` skill.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/coverage.py" --root .
```

Without `${CLAUDE_PLUGIN_ROOT}`, the script sits in the plugin checkout's root
`scripts/` directory (Codex keeps the whole checkout), or in `scripts/`
beside this SKILL.md (skills CLI).

Requires the session index (`/perdure:raw` first). Four buckets, in
descending strength of evidence:

- **CITED** — a record's *frontmatter* names the session id. Checkable.
  Deliberately not "a UUID appears somewhere in the record": that counted a
  quoted log line, and a sentence *declining* to record a session, as evidence.
- **WEAK** — a body mention, or a record whose window intersects the session's.
  Correlation, not evidence — say so when you report it.
- **UNEXPLAINED** — neither.
- **UNEVALUABLE** — no usable timestamps, so no check was possible. Report this
  separately: "I could not check" is not "I found nothing".

## How to report it

1. **Never call an unexplained session a violation.** The convention's rule:
   "Skip the record only when the whole task is one line in one file (a typo,
   a one-line fix), or a question or brainstorm that decides nothing."
   Many sessions in a healthy project are exactly that and legitimately have no
   record. This tool cannot know which; that judgement is the reader's.
2. **Say which numbers are checkable.** CITED is evidence. WEAK (a body
   mention or a time overlap) is a hint, and must be described as one.
3. **Read records-without-sessions carefully.** The population is the
   sessions started in the project's folder, a subfolder of it, or a worktree
   under it. Records describe a *repository*, and one session routinely edits
   a repo other than the one it started in. Work done from a session started
   elsewhere is invisible here. Say so rather than implying records are
   missing.
4. **To make coverage checkable**, add the session ids to a record's
   frontmatter, full or their first 8 characters, on one line:
   `sessions: 3f2a9c1d, 7be04e11`. Until records cite sessions, only the
   heuristic is available and the honest answer is "not established".

`--strict` exits 1 on unexplained sessions with at least `--min-prompts`
prompts (default 2). Pass the bar explicitly in CI: there is no defensible
universal threshold for "this should have been recorded".
