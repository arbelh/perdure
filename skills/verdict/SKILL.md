---
name: verdict
description: Run the workflow's closing review gate — obtain an independent
  substantive review of a defined scope (a workflow's modified files, a path, or
  an explicit list) and append the verdict to the workflow file in the records
  convention's schema. Use after implementation is complete and before declaring
  a workflow done. Accepts any independent reviewer — a reviewer the user names,
  an installed review agent, a generic read-only subagent carrying the inline
  rubric below, or a human — returning APPROVE / APPROVE WITH IMPROVEMENTS
  REQUESTED / DENY with file:line evidence.
argument-hint: "[workflow-slug | path | --files <a,b,c>] [--depth quick|full|security]"
---

# The Review Gate

## Why this gate exists

Empirical finding (9+ dogfood cycles, May 2026): without an explicit gate, the
review step gets silently skipped — code ships on passing tests + clean
type-checks alone. When an independent reviewer IS engaged, it finds real bugs
the other signals miss: concurrency corruption, ADR violations, security gaps,
coverage theater.

**The gate checks the record, not the producer.** What must exist before a
workflow closes is a verdict block in its `# Review` section, in the schema
below (canonical copy: `docs/RECORDS-CONVENTION.md`, also at
`references/RECORDS-CONVENTION.md` beside this SKILL.md in a skills-CLI install), or a
recorded skip. The closer checks that the section states one in an explicit
form (step 5; ADR-016), and that a verdict is stated, not which: a DENY closes
like an APPROVE, so the user's override decides (step 6). Who wrote it is
never checked. Any independent reviewer satisfies the gate —
another plugin's review agent, a generic subagent, a human. The reviewer never
writes the record; this skill (the parent session) appends it.

Outside Claude Code, `/perdure:<name>` means the `<name>` skill.

## Steps

### 1. Resolve the review scope — artifact-scoped by default

In priority order:
1. **`$1` as a path** that exists → review that file/directory.
2. **`$1` as a workflow slug** → `perdure/workflows/<date>-<slug>.md`'s
   `# Files modified` section is the scope.
3. **`--files a,b,c`** → explicit list.
4. **Sole in-progress workflow** → its `# Files modified`.
5. Otherwise ask.

The verdict goes to the record of the task under review: the slug given, else
the sole in-progress record; with none, show the verdict and write nothing.

**Scope to the artifact — the workflow's modified files or the diff — not the
whole repository.** Unscoped repo-wide reviews cost several times more for
little added signal on a bounded change; broaden deliberately only when the
change plausibly breaks distant code. Confirm the scope with the user before
dispatch: *"Reviewing N files: <list> — proceed?"*

### 2. Depth

`--depth quick` (bugs/security only) · `full` (default: correctness,
readability, architecture, security, performance) · `security`.

### 3. Obtain the independent review

Resolve the reviewer in this order — first match wins:

1. **A reviewer the user names** (an agent type, another plugin's review
   skill, or "I'll review it myself") always wins.
2. **A review-focused agent already installed** in this session's Agent tool
   roster (any plugin's reviewer or code-review agent). Dispatch it with the
   scope, depth, and the rubric below.
3. **A generic read-only subagent** (the built-in Agent tool, fresh context,
   no plugin required), carrying the full rubric below as its prompt.
4. **A human-authored verdict** pasted in the schema satisfies the gate with
   no dispatch at all.
5. **None of these** (no way to dispatch a reviewer, no person to ask): do not
   review it yourself. Close with `--skip-review "<reason>"`, which records the
   skip (the close skill's step 2).

Rubric — include it whatever the producer:

```
You are reviewing freshly-implemented code at <scope>.
[Context: what the code does, from the workflow file's Goal]

Sycophantic approval is the failure mode we detect for. If the code is good,
say so with evidence; if anything is questionable — security, race conditions,
hidden bugs, coverage gaps, ADR violations — surface it and push back. Do not
over-praise. Quantify concerns.

## Focus areas: [domain-specific, security-critical paths first]
## ADR alignment: [list perdure/decisions/ entries; verify adherence to each]
## Test coverage: adversarial or happy-path? coverage theater vs real validation?

## Output format
# Review summary
[APPROVE / APPROVE WITH IMPROVEMENTS REQUESTED / DENY]
# Critical findings (block ship) — finding + evidence <file>:<line> + fix
# Improvements requested (non-blocking)
# Observations
# What was good
```

Never simulate the review from this session — an independent pass is the point.
Never manipulate the reviewer's pushback.

### 4. Surface the verdict

Verdict prominently; critical findings as a numbered `file:line` list;
improvements collapsed if many; "what was good" for calibration.

### 5. Write the verdict under the record's `# Review` heading

Put the block's bullets under the existing `# Review` heading, in place of the
`(empty until …)` line. A re-review adds its bullets below the earlier ones,
under the same heading. Do not add a second `# Review` heading. If the record
has no `# Review` heading, add one before `# Outcome`, or at the end, at the
level of its other section headings. On a reopened record, the new block goes
below its `(pre-reopen …)` line, with a `Reviewed at` on or after the reopen.

Write the block as plain bullets, never in a code fence, an indented block,
a quote or an HTML comment: the closer reads those as examples. Keep the
`**Verdict**:` line in it, with its value first: `APPROVE`, `APPROVE WITH
IMPROVEMENTS REQUESTED` or `DENY`, then any note after a dash (` — …`). In the
verdict's own clause, parentheses included, a pending word (pending,
deferred, yet, TBD, TODO, awaiting, on hold, …; the convention lists them) or a
condition (after, until, once, if, when) states no verdict: `APPROVE (not yet
green)` is refused, `APPROVE — not yet green` is not. To close, the review
section needs a `Verdict:` line whose value starts with a verdict (as this
skill writes it), a line that starts with one, a recorded skip with its
reason, or a `Verdict` column in a table. Prose is not read: "Approved
overall." is refused, and the refusal names the line to add. A pending word
in the verdict's clause (`APPROVE (pending CI)`), the unfilled
`APPROVE | … | DENY` and an `ERROR` line state no verdict. Who reviewed is
never checked.

```markdown
- **Verdict**: APPROVE WITH IMPROVEMENTS REQUESTED
- **Reviewer**: <agent type, tool, or person>
- **Reviewed at**: <ISO 8601>
- **Reviewed SHA**: <git rev-parse HEAD; UNVERSIONED if no repo>
- **Reviewed scope**: <files>
- **Critical findings**: <N, one line each>
- **Improvements requested**: <N, one line each>
- **Disposition**: addressed | deferred to follow-up | accepted as-is
```

Never overwrite an earlier block; every review cycle stays in the record.

### 5b. Rot check before any close

(`${CLAUDE_PLUGIN_ROOT}` is the plugin directory, set by Claude Code. Without
it, the same scripts sit in the plugin checkout's root `scripts/` directory (a
Codex install keeps the whole checkout), in `scripts/` beside this SKILL.md (a
skills-CLI install), or in your clone of `github.com/arbelh/perdure`.)

Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/rot-lint.py" <workflow-file>` and show
the user anything it flags (advisory — it prints contradicting lines side by
side; status-vs-git flags need a human eye since commits by other work on
shared files can trigger them). A workflow must not be closed while its status
header contradicts its own body or git. (The close-gate
hook re-runs this lint automatically whenever an edit lands on a
record that already carries a terminal status — treat anything it injects the
same way. This manual step still matters for records with freeform status
lines, which the hook's gate deliberately skips.)

### 6. Ask what's next

- **DENY**: fix and re-review, or move the blockers to a follow-up record and
  re-review what remains. The record closes over a DENY only when the user
  overrides it: run `/perdure:close <slug>` with the DENY left in `# Review` and
  the override reason in `# Outcome` (`--outcome "<reason>"`). Never silently.
- **APPROVE WITH IMPROVEMENTS REQUESTED**: fix now, defer (create the follow-up
  record) or accept as known follow-ups; then close with `/perdure:close <slug>`.
- **APPROVE**: close it now with `/perdure:close <slug>`?

### 7. Headless behavior

No user to ask: end your output with a machine-parseable final line —
`VERDICT: APPROVE` / `VERDICT: APPROVE WITH IMPROVEMENTS REQUESTED` / `VERDICT: DENY` /
`VERDICT: ERROR — <reason>` — so a calling script can grep it (a skill cannot
set the CLI process's exit code). The verdict block is still appended; on DENY
the workflow stays `in-progress` for the caller.

## Anti-patterns

- Reviewing code you didn't change (scope to the artifact)
- Prompt-manipulating the reviewer into approval
- Closing after DENY without a recorded, explicit override

## Cost

Cost depends on the producer. A full artifact-scoped review by a strong-model
agent typically runs 30K–100K tokens (~$0.50–$3); the generic-subagent
fallback inherits the session model. Either way it is a fraction of an
unscoped repo-wide pass — scope to the artifact.
