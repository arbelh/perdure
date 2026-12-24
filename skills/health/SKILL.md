---
name: health
description: Show Perdure configuration health — the plugin-specific checks that
  first-party /doctor and /plugin list don't know about. Reports the CLAUDE.md
  marker block (or a records rule of your own), the block in Codex's
  AGENTS.md ($CODEX_HOME, else ~/.codex),
  preferences, records state, and whether the installed plugin version lags
  the source/marketplace. Read-only.
disable-model-invocation: true
disallowed-tools: Edit, Write, NotebookEdit
---

# Perdure health check

READ-ONLY report on the plugin-specific configuration layer. First-party tools
already cover generic health (`/doctor`, `/plugin list`, `/agents`) — this skill
checks only what THEY can't see:

## Checks

### 1. Version lag (installed vs available)

Read the installed version from `claude plugin list` (the `Version:` under
`perdure@…`), or from `~/.claude/plugins/installed_plugins.json` (the `version`
of the entry whose key starts with `perdure@`). Compare it with the `version`
in the marketplace clone's `.claude-plugin/plugin.json`
(`~/.claude/plugins/marketplaces/<marketplace>/`), which moves only with
`claude plugin marketplace update`: a clean result means not behind this
machine's copy of the marketplace.

If the installed version is older, lead the report with the nudge:

```
⚠ Installed Perdure v<X> lags available v<Y>.
  Update: claude plugin marketplace update perdure, then claude plugin update perdure@perdure   (then restart the session)
```

Silent version lag is a known failure mode (an earlier install once ran 3 months
stale) — this check exists so it can't happen quietly.

### 2. Personal configuration (~/.claude/, Codex's folder)

Codex's folder is `$CODEX_HOME` when that variable is set, else `~/.codex`
(`printenv CODEX_HOME` says which). Below, `~/.codex/AGENTS.md` means
`AGENTS.md` in that folder.

- `~/.claude/CLAUDE.md` contains the `<!-- perdure-records:begin -->` …
  `<!-- perdure-records:end -->` marker block. Without it, look for a records
  rule of the user's own (a line that names `/perdure:start` or
  `perdure/workflows/`): report it as found outside the markers, with its line
  numbers, not as missing. Both present: say so, since two rules can disagree.
- When Codex's folder exists, Codex gets the records rule from either of two
  places: `~/.codex/AGENTS.md` carrying the same marker block (Codex reads that
  file in every project), or Perdure's session-start hook (4.4.0 and later)
  once the user has trusted it: a `[hooks.state]` entry naming
  `codex-session-start.json` in Codex's `config.toml` that has a
  `trusted_hash` and does not say `enabled = false`. Either → `✓`, naming
  which. Where the file carries the rule, the hook does not repeat it; it
  still prints the project's lessons index when lessons are on and the
  project has `perdure/lessons/` (4.5.0). For the hook,
  add that the hash is not compared with the current hook, so a hook changed
  since it was trusted still reads `✓` here while Codex asks to review it
  again. Neither → `✗` with the fixes: trust the hook in Codex's `/hooks`, or
  `/perdure:install`.
  A records rule of the user's own there is reported as in
  `~/.claude/CLAUDE.md`. Only Perdure's marker block silences the Codex hook:
  with a records rule of the user's own and no markers, Codex gets both. When a
  non-empty `AGENTS.override.md` sits in the same folder, say that Codex reads
  it instead of `AGENTS.md`, so the block is not read while the override is
  non-empty. No Codex folder: skip this line.
- Inside a project: `<project root>/AGENTS.md` carries the marker block,
  reported like the CLAUDE.md one.
- `~/.claude/perdure-preferences.json` exists. Show:
  - the active values. A key the file lacks takes the value the code reads
    while it is missing; say which keys, and that value:
    `auto-promote-decisions` heuristic, `auto-archive-before-compact` off (the
    hook archives only on an explicit `true`), `rot-lint-at-close` on,
    `handoff-regen-at-close` on, `commit-archives` off, `lessons` on,
    `lessons-log` off
  - the ones that differ from today's defaults, each with the default beside
    it. Defaults, as `/perdure:install` writes them:
    `auto-promote-decisions: heuristic`, `auto-archive-before-compact: true`,
    `rot-lint-at-close: true`, `handoff-regen-at-close: true`,
    `commit-archives: false`, `lessons: true`. Install does not write
    `lessons-log`; while it is missing the log is off
  - keys the current schema ignores, listed by name (`workflow-files`,
    `verbose-status`, `parallel-exploration`, `orchestration-mode`,
    `suggest-agent-skills`, `auto-reindex`, `archive-location`,
    `headless-budget-usd`, `headless-result-inline-threshold`,
    `agent-permissions-approved`, or any other key the schema does not name)
  - its `schema-version`, against today's 4

  A value that differs is a choice, not a fault: mark it `○`. To move to the
  defaults, `/perdure:install` offers an update and keeps the file on enter.
  With no preferences file, every key takes its while-missing value: say that
  nothing is archived before compaction.

### 3. Current project records

If in a project directory:
- `perdure/workflows/` — count files by status (scan frontmatter; no index file exists)
- `perdure/decisions/` — count ADRs
- `perdure/lessons/` — count lessons by `status:` (only `identified` ones can
  be delivered); say whether lessons are on (`"lessons": false` under
  `preferences`, or at the file's top level, turns them off; so does
  `PERDURE_LESSONS`: `printenv PERDURE_LESSONS`; `off`, `0` or `false` turns
  them off for that process). Say what this agent gets: Claude Code, the index
  at session start and the full lesson after a matching call; Codex, the index
  only; Antigravity, Cursor and Grok Build, the index and the full lesson
  after a matching read or command; Grok CLI, the same plus MCP calls, the
  index arriving with the first read, command or MCP call; other agents, the
  directive's pointer. The record lint's lesson
  mode, `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/rot-lint.py" --lessons .`
  (it writes nothing; without `${CLAUDE_PLUGIN_ROOT}`, the same script sits in
  the plugin checkout's root `scripts/` directory, or in `scripts/`
  beside this SKILL.md in a skills-CLI install), names the lessons the hooks
  withhold: past their cutoff, anchor text gone, withholding flags, too large
  or malformed. When
  `lessons-log` is `true`, say that `~/.claude/perdure-lessons-log.jsonl`
  receives one line per index and per matched lesson (the repository's path,
  lesson file names, tool names, ids, counts and outcomes; no lesson text),
  and give its size
- `perdure/archives/` — count archives; note whether `.gitignore` covers them and
  whether that matches the `commit-archives` preference

### 4. Report

Plain markdown, short sections, symbols `✓` configured / `✗` missing (with the fix
command) / `○` optional. End with either the prioritized fix list (what to run,
what it changes) or:

```
🎉 Fully configured — nothing to fix.
```

## Safety rules
- NEVER modify files; reading files, `printenv CODEX_HOME`, `printenv
  PERDURE_LESSONS`, `claude plugin list` and `rot-lint.py --lessons .` is the entire
  surface
- Missing/unreadable file → `✗`, not an error
- Show absolute paths so the user can investigate
- Outside a project directory, skip the project section
