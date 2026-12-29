# Perdure

**Memory skills for AI agents.**

**Resume anywhere. Any task, any session, any model, from a checkout.**

A record is what a senior engineer leaves behind: what was decided, what was
ruled out, what comes next. Perdure has AI agents write it as they work, keeps
it in git beside the code, and checks it like code, so a checkout is the full
context for the next session, the next agent, or you in three weeks.

**How it works.** A plugin for Claude Code, Codex, Antigravity, Grok, and
Cursor (with the Grok Build app), and a skill pack for 70+ other agents.
Install it, add its instructions to your `CLAUDE.md` or the project's
`AGENTS.md` (`/perdure:install` writes them for you in Claude Code), and the
agent keeps one markdown record for each task that changes files or decides
something, in your repository, as it works; a Python script checks the record
when the task closes and generates a one-page handoff. No service, no account,
nothing to keep running.

The check is a linter for records: a closed record carries its review or a
written reason for skipping one, a status line that says nothing was committed
is checked against git, and the report states what it covered.

**Quick install**, Claude Code (Codex and other agents: Quick start below):

```bash
claude plugin marketplace add arbelh/perdure
claude plugin install perdure@perdure
```

Then, in a new Claude Code session, `/perdure:install` installs the recommended
setup on enter. From the next session on, the record opens itself.

A real record, from the repository Perdure was built in, trimmed:

```markdown
---
workflow: dev-changelog-and-plain-tags
status: completed
started: 2026-09-15T15:08:55-07:00
updated: 2026-09-15T15:09:28-07:00
---

# Goal

Keep the full changelog in the dev tree at CHANGELOG.md (never exported); public
tags are plain vX.Y.Z

# Decisions

- Dev tree: `CHANGELOG.md` at root, full internal history, never exported.
  Public: no changelog file; GitHub Releases with notes from …
- Tags: plain `vX.Y.Z` in the public repository.

# Next step

Done. Future releases: add the internal entry to CHANGELOG.md, write
maintainer/RELEASE-NOTES-<version>.md, tag …

# Review

Review: skipped — file move and pointer updates pinned by the gate; no
reviewer dispatched.
```

```
  START          WORK           REVIEW         CLOSE                   RESUME
┌───────────┐  ┌───────────┐  ┌───────────┐  ┌───────────┐           ┌───────────┐
│ one record│─▶│  what was │─▶│independent│─▶│lint · gate│─ ─ ─ ─ ─ ▶│ checkout. │
│per unit of│  │  decided, │  │  verdict, │  │  HANDOFF  │new session│ any model.│
│   work    │  │ set aside │  │  appended │  │ on verdict│ new agent │ continues.│
└───────────┘  └───────────┘  └───────────┘  └───────────┘           └───────────┘
  start                         verdict        close                   continue
```

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
    <source media="(max-width: 640px)" srcset="docs/assets/banner-narrow.svg">
    <img src="docs/assets/banner.svg" alt="Perdure. Start, work, review, close; then, in a new session or a new agent, resume with any model." width="100%">
  </picture>
</p>

---

## Why Perdure?

The session ends. The context compacts, or a different model picks up the task.
The plan is gone, the paths you ruled out are back on the table, and the agent
is about to try the one you rejected last week.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/two-sessions-dark.svg">
    <source media="(max-width: 640px)" srcset="docs/assets/two-sessions-narrow.svg">
    <img src="docs/assets/two-sessions.svg" alt="The record travels with the code; the next session starts where the last one stopped. With Perdure: work plus record, session ends, continue, any model. Without Perdure: work, session ends, context gone, re-explain." width="100%">
  </picture>
</p>

Perdure makes the checkout the memory. Install once, add its instructions,
and the model opens a record when a task begins, writes it as it works, and
closes it through the check, which needs a verdict or a recorded skip. Nothing
else changes in how you work.

If you know decision records, you know half of Perdure. The other half is the
same idea applied to the whole task, written by the agent and checked by a
script.

It works beside any skill pack: they make the agent build well, Perdure makes
it remember. In daily use on the author's production repositories since March
2026.

---

## What you get

- **Nothing to re-explain.** The next session, or the next model, reads the record and continues.
- **Decisions on the record.** Every choice, and every path set aside, written down where the code lives.
- **A check that shows its work.** It reports the contradictions its checks can see, and names what it did not check. A pass is not proof that a record is still true.
- **Lessons when they apply.** A task that learned something the hard way may leave a short lesson. In Claude Code, Antigravity, Cursor and Grok CLI the next agent gets an index at session start (lessons tied only to files are left out of it; in Grok CLI it arrives with the first read, command or MCP call) and the full lesson after reading the same file or running the same command; Codex gets an index that includes them, and other agents a pointer to the folder.
- **No service, no account.** Plain markdown files in your repository, and nothing else to keep running.

---

## Quick start

<details open>
<summary><b>Claude Code</b></summary>

```bash
claude plugin marketplace add arbelh/perdure
claude plugin install perdure@perdure
```

Then, in a new Claude Code session (an open one needs `/reload-plugins` first):

```
/perdure:install
```

**What the plugin adds:** the `/perdure:*` commands, and hooks that

- run the lint on its own when a record closes;
- archive the session to `perdure/archives/` (kept out of git) before each
  compaction, `/compact` included, once the preferences file turns it on;
- bring lessons to the agent as it works.

**What `/perdure:install` adds:** the automation. Enter takes the recommended
setup; "adjust" walks the options. The recommended setup

- writes the records directive into `~/.claude/CLAUDE.md`, so from the next
  session the model opens a record when a task begins and closes it when the
  work is done, without being asked;
- adds the rules to the project's `AGENTS.md` (and Codex's, when installed);
- writes the preferences file, when there is none.

Until then, or if you skip it, you drive with `/perdure:start`.

**Settings**, under `preferences` in `~/.claude/perdure-preferences.json`:

- `"lessons": false` turns lessons off; the directive's pointer to
  `perdure/lessons/` stays until you remove it.
- `"auto-archive-before-compact": false` stops the archiving.

**Check, remove, update:**

- `/perdure:health` checks the setup.
- `/perdure:uninstall` removes the directive, the `AGENTS.md` marker blocks
  (the project's, and Codex's `~/.codex/AGENTS.md`) and the preferences file;
  `claude plugin uninstall perdure@perdure` removes the plugin.
- `claude plugin marketplace update perdure`, then
  `claude plugin update perdure@perdure`, moves you to the newest release.

</details>

<details>
<summary><b>Any agent, one command</b> (Codex, Copilot, Windsurf and 70+ more)</summary>

The open [skills CLI](https://github.com/vercel-labs/skills) installs Perdure's
fifteen skills into the agent of your choice:

```bash
npx skills add arbelh/perdure                     # all fifteen skills
npx skills add arbelh/perdure --list              # browse first
npx skills add arbelh/perdure --skill continue    # just the one you need
npx skills add arbelh/perdure -g                  # every project, not only this one
```

> **Nothing else to clone for the checks.** Each skill that runs one carries
> `scripts/`: Python 3, no dependencies. For the instructions, copy
> [templates/AGENTS.md](templates/AGENTS.md) into `AGENTS.md`, or append its marker block.

For Cursor, Grok Build and Grok CLI, use their own sections below. Grok CLI
also reads `~/.cursor/skills` and `~/.agents/skills`, so a copy there loads
every skill twice beside its plugin.

</details>

<details>
<summary><b>Codex CLI, native plugin</b></summary>

```bash
codex plugin marketplace add arbelh/perdure
codex plugin add perdure@perdure
```

Codex CLI 0.122 or later. The same fifteen skills; Codex keeps the whole
checkout in its plugin cache, so the checks are in its `scripts/` directory.

**Hooks:** trust Perdure's hooks when Codex lists them in `/hooks`.

- `codex-session-start.json` gives each session the records rule (Codex 0.131
  or later) and the lessons index. Before 0.131 plugin hooks are off by
  default, so copy [templates/AGENTS.md](templates/AGENTS.md) into the
  project's `AGENTS.md` for the rule.
- The `hooks.json` entries run too. The record lint runs when Codex patches a
  closed record or a lesson, and refreshes a stale HANDOFF page then; the
  lessons entries stay silent; the archive entry finds no Claude Code
  transcript (with archiving on, it logs one line before each compaction).

**Turning it off:** to turn the rule off, leave its hook untrusted or remove the
plugin. To drop only lessons, put `{"preferences": {"lessons": false}}` in
`~/.claude/perdure-preferences.json`.

**Update, remove:**

- `codex plugin marketplace upgrade perdure` updates. Then trust Perdure's
  hooks again in `/hooks`: until you do, Codex skips them without a warning.
- `codex plugin remove perdure@perdure` removes it.

</details>

<details>
<summary><b>Antigravity, plugin</b></summary>

```bash
git clone https://github.com/arbelh/perdure ~/perdure-plugin   # skip if you already cloned it
agy plugin install ~/perdure-plugin
```

Antigravity loads Perdure as its own plugin (`.antigravity-plugin/plugin.json`):
the fifteen skills, the records rule as a plugin rule (`rules/AGENTS.md`),
which every session follows while the plugin is enabled, and the hooks
(`hooks.json`). A session starts with the lessons index, and a lesson about a
file the agent reads or a command it runs arrives before the agent's next step.
When the agent edits a closed record, the lint's findings arrive the same way.
Calls to MCP tools are not matched there, and Antigravity has no event for the
pre-compact archive.

**Turning it off:** `agy plugin disable perdure` turns the plugin off. To drop
only lessons, put `{"preferences": {"lessons": false}}` in
`~/.claude/perdure-preferences.json`.

**Update, remove:**

- `git -C ~/perdure-plugin pull`, then `agy plugin install ~/perdure-plugin`
  again, updates.
- `agy plugin uninstall perdure` removes it.

</details>

<details>
<summary><b>Grok CLI, plugin</b></summary>

```bash
grok plugin install https://github.com/arbelh/perdure --trust
```

The fifteen skills and Perdure's hooks: lessons after a file read, command or
MCP call they name, and the record lint when the agent edits a record or a
lesson. Grok gives a session-start hook no way to reach the agent, so the
lessons index arrives with the agent's first file read, command or MCP call,
not with an edit. After a compaction it arrives again the same way, and
lessons already given can arrive again. With `auto-archive-before-compact`
on (install writes it), the session is archived before each compaction, from
the transcript Grok keeps in `~/.grok/agent-host/projects/`.
Seen live in Grok CLI 2.0.25, headless: the index and a file's lesson after a
read, the hand-close note after an edit that closed a record, and the
PreCompact and PostCompact hooks of a `/compact`.
Grok also reads `~/.claude/CLAUDE.md`,
so the records directive `/perdure:install` writes there applies; without it,
copy [templates/AGENTS.md](templates/AGENTS.md) into the project's `AGENTS.md`.
Grok runs plugin hooks only in folders you have trusted: run `/hooks-trust`
in a session there, or start Grok there once with `grok --trust`. Trust
covers the whole repository. A headless run (`grok -p`) in a folder you have
not trusted runs none of them.

Update with `grok plugin update perdure`; remove with
`grok plugin uninstall perdure`. Install from GitHub, not from a local
folder: a local install is a copy without the links inside `skills/`, and
`update` does not refresh it (uninstall, then install again).

</details>

<details>
<summary><b>Grok Build desktop and Cursor</b></summary>

```bash
git clone https://github.com/arbelh/perdure ~/perdure-plugin   # skip if you already cloned it
python3 ~/perdure-plugin/scripts/install-cursor.py
```

The Grok Build desktop app's agent is Cursor's. The installer writes a copy of
the plugin to `~/.cursor/plugins/local/perdure` and adds Perdure's hooks to
your user hooks file, `~/.cursor/hooks.json`, keeping its other entries (a
rewrite reformats the file; the values stay the same). Then:

1. Reload the window, for the editor's agent chat.
2. Restart each running worker, for Grok Build's Project chats:
   `pgrep -fl 'worker start --worker-dir'` lists them, and `kill <pid>` stops
   one. Grok Build starts a fresh one, sometimes only after you quit and
   reopen the app.

- **Agents Window:** the fifteen skills and the records rule, as an
  always-apply rule (seen on Grok Build 3.35). Project chats on your machine
  run on a worker per repository, which runs no plugin hooks but runs the
  user hooks file, read when the worker starts. Once that repository's worker
  has restarted (step 2), they get lessons through it (seen: the index once,
  and a lesson after a read) and the record lint (seen through Grok Build's
  agent CLI, `cursor-agent`, not yet on a worker). Until then, lessons reach
  them through the rule's pointer to `perdure/lessons/`. Their transcripts
  stay in the worker's own store, so nothing archives them before compacting.
  Hosted cloud chats get nothing local. Known limit: Grok CLI with
  `[features] cursor_hook_entries` on (off by default) runs the user file's
  entries too but drops what they answer, so a lesson can count as delivered
  there without being seen.
- **The editor's agent chat:** the same, plus lessons by hook: the index when
  a chat starts, and a lesson about a file the agent reads or writes, or a
  command it runs, after the call. Seen on Grok Build 3.35: the index and a
  lesson after a read. A chat the window restores while it reloads can miss the
  index; a new chat gets it.
- **The record lint** runs when the agent writes a record that is closed, as
  in Claude Code. The note about closing through the closer comes only when
  the write closed it (the record was not closed in git's `HEAD`).
- **The archive before compacting** covers the editor's chats and the agent
  CLI's (`cursor-agent`), whose transcripts are on your machine, once
  `auto-archive-before-compact` is on. A chat is archived only from the
  transcript Cursor keeps under its own workspace folder, into that
  workspace's project. Cursor's transcript keeps no tool
  results, so neither does the archive. `/perdure:archive <chat id>` archives
  one by hand.

Calls to MCP tools are not matched. The editor's agent runs both the plugin's
hooks and the user file's, and the Claude Code plugin's too when it is
installed; they share one state per chat, so each lesson, lint answer and
archive comes once, as long as the Claude Code plugin is the same version.
Update both: in a live run, an older Claude Code copy added a hand-close note
the current build does not give.

**Update, remove:** `git -C ~/perdure-plugin pull`, then run the installer
again; `--uninstall` removes the copy and Perdure's entries from
`~/.cursor/hooks.json`. It replaces or removes only a folder it installed.
`--no-user-hooks` leaves the user hooks file alone.

</details>

<details>
<summary><b>No agent: CI, or by hand</b></summary>

```bash
git clone https://github.com/arbelh/perdure ~/perdure-plugin   # skip if cloned; not ~/perdure: home-folder notes live there
cd your-project
python3 ~/perdure-plugin/scripts/rot-lint.py --strict .   # exits 1 on any finding, an open record's unwritten plan included
python3 ~/perdure-plugin/scripts/handoff.py . --check     # exits 1 when the page is stale or missing
```

</details>

---

## Commands

| What you're doing | Command | Key principle |
|---|---|---|
| Pick up where you left off | `/perdure:continue` | Any session. Any model. |
| See where things stand | `/perdure:handoff` | Orientation in one page |
| Start a task | `/perdure:start` | One record per task |
| Get an independent review | `/perdure:verdict` | A second pair of eyes, on the record |
| Close it out | `/perdure:close` | Closes on a verdict or a recorded skip |
| Record a decision | `/perdure:decide` | Outlives the task |
| List your tasks | `/perdure:list` | Everything open, at a glance |

Any other agent: the same skills by name — `continue`, `handoff`,
`start`, `verdict`, `close`, `decide`.

---

## All fifteen skills

The commands above are the daily path. Every skill is a plain `SKILL.md` any
agent can read, with its scripts beside it.

### Record the work

| Skill | What it does | Use when |
|---|---|---|
| [start](skills/start/SKILL.md) | Opens one record for the task, with the sections the convention names | You begin a task that changes files or decides something |
| [continue](skills/continue/SKILL.md) | Resumes from the record, in any session, with any model | A new session opens, or a different model picks the task up |
| [close](skills/close/SKILL.md) | Lints, checks the verdict, captures any lessons, sets the status, writes the HANDOFF page | The work is done and reviewed |
| [lessons](skills/lessons/SKILL.md) | Lists the lessons as the hooks show them, adds one, retires one with a reason, renews one after checking it, and checks them all | A lesson is wrong, enforced by a test now, or near its cutoff |
| [list](skills/list/SKILL.md) | Every record and its status, at a glance | Before you start anything, to see what is open |

### Judge it

| Skill | What it does | Use when |
|---|---|---|
| [verdict](skills/verdict/SKILL.md) | An independent review, appended to the record; closing needs one, or a recorded skip | Before you call a task done |
| [decide](skills/decide/SKILL.md) | A decision record that outlives the task, alternatives included | A choice will outlive the task: architecture, data, cost, security |
| [decisions](skills/decisions/SKILL.md) | The decisions in force, superseded, or rejected | Before you change something an earlier decision covers |

### Hand it over

| Skill | What it does | Use when |
|---|---|---|
| [handoff](skills/handoff/SKILL.md) | The one-page orientation, generated from the records; `--check` confirms it is current | Handing the project to someone else, or to yourself next month |
| [archive](skills/archive/SKILL.md) | A Claude Code session, a Cursor chat or a Grok CLI session, as portable markdown, local by default | A session worth keeping as text, before compaction or at day's end |

### Measure it

| Skill | What it does | Use when |
|---|---|---|
| [raw](skills/raw/SKILL.md) | An index of the Claude Code sessions that ran: the denominator for coverage | Measuring how much of the work left a trail |
| [coverage](skills/coverage/SKILL.md) | How many Claude Code sessions left a record, and how strong each link is | Asking which sessions never left a record |

### Set up

| Skill | What it does | Use when |
|---|---|---|
| [install](skills/install/SKILL.md) | Adds the records directive to CLAUDE.md, the project's AGENTS.md and Codex's, and writes the preferences file; optional | Once, after installing the plugin in Claude Code |
| [health](skills/health/SKILL.md) | Checks the setup and the installed version | Something seems off, or after an update |
| [uninstall](skills/uninstall/SKILL.md) | Reverses install, nothing else | You want the directive and preferences gone |

---

## What the check tells you

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/lint-output-dark.svg">
    <source media="(max-width: 640px)" srcset="docs/assets/lint-output-narrow.svg">
    <img src="docs/assets/lint-output.svg" alt="Checked: every record, against every check. Not checked: whatever was skipped, named with its reason. Verdict: a pass, or the exact contradiction found. A pass means exactly what it says." width="100%">
  </picture>
</p>

It runs at every close: the close skill runs it in every tool, and in Claude
Code, Codex, Antigravity, Cursor, Grok Build and Grok CLI a hook runs it on its own.
Nothing is counted as passed that was never looked at.

---

## How it works

Every record follows one anatomy:

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ perdure/workflows/2026-09-15-greet-fn.md                                     │
│                                                                              │
│ ┌─ Frontmatter ────────────────────────────────────────────┐                 │
│ │ workflow: greet-fn                                       │                 │
│ │ status:   in-progress | parked | completed | abandoned   │                 │
│ │ started:  2026-09-15T09:12:00Z                           │                 │
│ │ updated:  2026-09-15T10:40:00Z                           │                 │
│ └──────────────────────────────────────────────────────────┘                 │
│                                                                              │
│ # Goal           → one to three sentences                                    │
│ # Plan           → checkboxes                                                │
│ # Findings       → what exploration and work returned                        │
│ # Decisions      → choices made; lasting ones become decision records (ADRs) │
│ # Files modified → as edits land                                             │
│ # Open questions → what is unresolved                                        │
│ # Next step      → always current: the resume point                          │
│ # Review         → the verdict block; the gate reads it                      │
│ # Outcome        → filled at close                                           │
└──────────────────────────────────────────────────────────────────────────────┘
```

**Key design choices:**

- **One file per task.** Records shard per task, so parallel work never fights over a record. The shared files are the HANDOFF page, which you regenerate after a merge, and the decision index.
- **Status is a vocabulary.** Four words the checks can read: `in-progress` (or `active`), `parked`, `completed`, `abandoned`. `closed`, `done` and `finished` trip the close gate, which asks for the canonical word. Any other word escapes the gate, and the lint names that record as unchecked.
- **The gate checks the record, not the reviewer.** Any independent verdict in the schema satisfies it: another plugin's agent, a generic subagent, a person. To close, the review section needs a `Verdict:` line whose value starts with a verdict, a line that starts with one, a recorded skip with its reason, or a `Verdict` column in a table; prose is not read, and the refusal names the line to add.
- **Derived pages are generated, never edited.** The HANDOFF page is rebuilt from the records. An agent's edit of it earns a warning, `--check` fails on any hand edit, and the next close rebuilds it.
- **Checks report their coverage.** Every run ends with which checks ran on which records, and why the rest did not.

Three layers, each worth a different degree of trust:

| Layer | What it holds | Who produces it |
|---|---|---|
| **Asserted** | the records: what was decided, set aside, still open | whoever did the work |
| **Observed** | an index of the sessions that ran | the `raw` skill, from Claude Code's session files |
| **Derived and checked** | the HANDOFF page, the lint, coverage | scripts, from the two layers above |

The checked layer only ever reports what it read, and says so. The full account
is in [docs/THREE-LAYERS.md](docs/THREE-LAYERS.md).

---

## How it compares

| | session resume (per tool) | a notes file | Perdure |
|---|:-:|:-:|:-:|
| lives in your repository, versioned with the code | — | ✓ | ✓ |
| readable by any tool, any model | — | ✓ | ✓ |
| checked for contradictions | — | — | ✓ |
| reports what it did not check | — | — | ✓ |
| a review verdict before a task closes | — | — | ✓ |

---

## What ships

| Piece | What it is |
|---|---|
| **The convention** | [docs/RECORDS-CONVENTION.md](docs/RECORDS-CONVENTION.md): one record per task under `perdure/`, decision records, a review-verdict schema. Plain markdown; any agent can follow it. |
| **The lint** | `scripts/rot-lint.py`: deterministic checks on each record and on decision ids, and a coverage table for every run. The skills run it at every close; `--strict` for CI. |
| **The close gate** | a hook that lints a record as it closes and keeps the HANDOFF page current. |
| **The review gate** | `/perdure:verdict` appends an independent verdict. Closing needs a verdict or a recorded skip in `# Review`. |
| **The HANDOFF page** | `perdure/HANDOFF.md`, built from the records: what is in force, what is open, each claim with its source. Created at the first close, kept current by the close gate; `/perdure:handoff --check` confirms it. |
| **Coverage** | `/perdure:raw` indexes the sessions that ran; `/perdure:coverage` shows how many produced a record. |
| **Archives** | `/perdure:archive` exports Claude Code sessions, Cursor chats and Grok CLI sessions to markdown under `perdure/archives/`, local by default. |
| **Decisions** | `/perdure:decide`, `/perdure:decisions`. |
| **Lessons** | `perdure/lessons/`: short lessons the working agent writes at close after a correction, a check that failed then passed, a repeated mistake or an overturned belief, checked by `scripts/new-lesson.py` and kept with `/perdure:lessons` (list, add, retire, renew, check). Shown as unverified hints that never stop a tool call: in Claude Code, Antigravity, Cursor and Grok CLI an index at session start (in Grok CLI with the first read, command or MCP call) and the full lesson after a matching file read or command (in Claude Code and Grok CLI, an MCP tool call too); in Codex the index only. Committed with the work; a correction quotes what the person said. Off: `"lessons": false` under `preferences` in `~/.claude/perdure-preferences.json`; this stops capture and the hooks, and the records directive still points agents at `perdure/lessons/` until you remove that line or the folder. Details: [the convention](docs/RECORDS-CONVENTION.md#lessons). |

**Folder structure** in your project (in the home folder, `~/perdure`):

```
perdure/
├── workflows/       one record per task
├── decisions/       decision records and their index
├── lessons/         one short lesson per file
├── HANDOFF.md       generated from the records
├── raw/INDEX.jsonl  one line per session that ran
└── archives/        session transcripts, gitignored
```

---

## Releases

Every release passes a deterministic eval gate and isolated end-to-end dry
runs against the exported checkout, then ships through a whitelist export.
The published tree is the plugin, exactly as installed.

A companion plugin, **perdure-team** (five specialist agents), will be
published at a later time.

---

## Contributing

Small changes that keep the plugin small land fastest. [CONTRIBUTING.md](CONTRIBUTING.md)
says what to check before a pull request and what shape a skill, a script, or a
tool adapter takes.

---

## Author

<table><tr>
<td><img src="https://github.com/arbelh.png?size=120" width="60" height="60" alt="Arbel Hakopian"></td>
<td><b>Arbel Hakopian</b> · <a href="https://github.com/arbelh">@arbelh</a></td>
</tr></table>

---

## License

MIT. Use it in your projects, teams, and tools.
