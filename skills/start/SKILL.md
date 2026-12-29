---
name: start
description: Start a new Perdure workflow with a persistent state file. Writes
  the plan and the decisions before the first edit, then creates
  perdure/workflows/YYYY-MM-DD-<slug>.md per the records convention and prepares
  the state structure to be updated at each checkpoint. Use at the start of any
  task that changes files or decides something, planning and reviews included,
  so the work survives compaction, /clear, or a new session — this is the entry
  point of the golden loop (start → work → review gate → close/archive).
argument-hint: "[slug]"
---

# Start a New Workflow


You are creating a persistent workflow state file. This file survives compaction,
session ends, and `/clear` — the work can always be resumed from it, by you, a
teammate, or a fresh agent reading the repo.

**The loop this starts:** `start` → the work → **review gate**
(`/perdure:verdict`) → close. One loop, every task shape.

Outside Claude Code, `/perdure:<name>` means the `<name>` skill.

> **Not a Dynamic Workflow.** Claude Code's built-in Dynamic Workflows (`ultracode`)
> are ephemeral in-session scripts; this skill creates a **durable state file** that
> persists across sessions. The two compose — a Dynamic Workflow can be the execution
> engine inside a tracked workflow.

## Arguments
- `$1` — the workflow slug (lowercase, hyphens). Example: `add-jwt-refresh-tokens`.
- If absent, derive one from the task in context. Never ask for it.

## Steps

### 1. Write the plan and the decisions before touching code

From the request as it stands, draft three things:

- **The plan**, as checkboxes: the deliverables the user named, one per line,
  including the tests and the docs when the request asks for them.
- **The decisions** the request already settles: the constraints it fixes, the
  approaches it rules out, and why.
- **The first next step** — the resume point a fresh session would start from.

Do this before the first edit; for planning or a review, as soon as a decision
is reached. If you cannot plan yet, the first item is the exploration itself
and the second is "write the plan from what exploration shows". Never leave the
scaffold placeholder lines: a placeholder plan is a lint finding
(`placeholder`) and the closer refuses to close over it.

A record whose plan was never written exists but carries nothing: a session
resuming from it reads a goal and starts over.

### 2. Create the workflow file

The canonical schema (frontmatter keys, recommended sections, statuses, commit
policy) is `docs/RECORDS-CONVENTION.md` in this plugin, also at
`references/RECORDS-CONVENTION.md` beside this SKILL.md in a skills-CLI install — defer to it. Concretely:

Create it at the project root: the nearest folder at or above this one that
holds `perdure/` or `.git`, so the search never goes above the repository top
or the home folder, nor, outside the home folder, into a folder another user
owns or every user can write (such as `/tmp`); when none does, this folder. That is `archive_root` in `scripts/_paths.py`, and
from there `project_root`, which `new-lesson.py`, `next-adr-id.py` and the
lessons hooks use, finds the record too.

```bash
mkdir -p perdure/workflows
```

When that root is the home folder, this is `~/perdure/workflows/`: the notes
stay in `~/perdure`, and the report says so.

Write `perdure/workflows/<YYYY-MM-DD>-<slug>.md`:

```markdown
---
workflow: <slug>
status: in-progress
started: <ISO 8601 with its UTC offset, e.g. 2026-12-17T09:00:00-08:00>
updated: <ISO 8601 with its UTC offset>
---

# Goal
<1-3 sentences, derived from the request in context; never ask>

# Plan
- [ ] <the plan items from step 1 — never the scaffold placeholder>

# Findings

# Decisions
- <the decisions from step 1, if the request settles any>

# Files modified

# Open questions

# Next step
<the first next step from step 1>

# Review
(empty until the review gate runs; see docs/RECORDS-CONVENTION.md)

# Outcome
```

Before creating, look for `perdure/workflows/*-<slug>.md` on any date, and in
the `<YYYY>/` folders. Never overwrite an existing file. When it is this task's
record, continue in it as the continue skill does: read it, say the
`Resumed from Perdure: …` line, and go on from `# Next step`. Otherwise derive
a different slug. The scaffolder refuses only today's file.

These sections are the recommended shape; the one check is that `# Plan` holds
checkbox items. Real workflow files are freeform markdown otherwise, and that's
fine. Update at checkpoints, not every turn.

Workflow files are **committed by default** — they are the context a checkout
carries for whoever picks the work up next. (Archives are the opt-in privacy
layer, not these.)

### 3. Report

Say it in one passing line, then go on with the work. Never ask whether to
keep the record.

```
Record opened: perdure/workflows/<date>-<slug>.md (/perdure:continue <slug> resumes it)
```

In the home folder, the line names `~/perdure`:

```
Record opened in ~/perdure, since this session runs in your home folder: ~/perdure/workflows/<date>-<slug>.md (/perdure:continue <slug> resumes it)
```

At the project's first record (no other record under `perdure/workflows/`),
add one line:
`To see the resume, start a fresh session (or /clear) and run /perdure:continue.`

With someone who does not code, say "note" for record and "where we left off"
for the resume. At the first note in a folder outside a repository, add, to
them only: "These notes are plain files in this folder; anyone who can open it
can read them. Tell me what is confidential and I'll leave it out."

### 4. Before you call the work done

Run `/perdure:verdict <slug>` first. Tests and type-checks are necessary but
not sufficient; the reviewer catches what they miss. The verdict lands in
`# Review`, and a `# Review` that states no verdict or recorded skip is a gate
violation; prose is not read.
To skip consciously, record `Review: skipped — <reason>` in its place; the
skip becomes part of the record. A plan that is dropped is closed as
abandoned, with one line on why. The closer's `--abandon "<why>"` also
records that line as the review skip.

## Autonomous / zero-turn creation

For `claude -p`, cron, or CI flows where the file should exist deterministically
before any model turn:

(`${CLAUDE_PLUGIN_ROOT}` is the plugin directory, set by Claude Code. Without
it, the same scripts sit in the plugin checkout's root `scripts/` directory (a
Codex install keeps the whole checkout), in `scripts/` beside this SKILL.md (a
skills-CLI install), or in your clone of `github.com/arbelh/perdure`.)

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/new-workflow.py" <slug> --goal "<goal>" \
  --plan "<item>" --plan "<item>" --decision "<text>" --next "<first step>"
```

Same schema, no model involvement, refuses to overwrite (exit 2 if exists).
It writes under `--root` (default: the current folder), so run it from the
project root or pass `--root <project root>`.
`--plan` and `--decision` repeat. Left out, `--plan` keeps the placeholder line
and the script says so on stderr — the lint then reports it as `placeholder`.
Left out, `--next` likewise leaves `(fill — the resume point)`, which the lint
reports.

## Safety rules

- **Never overwrite** an existing workflow file
- **Single writer** during active work; updates at checkpoints, concise entries
- **One record per task**: the same slug means continuing in the existing
  record, never a second one
