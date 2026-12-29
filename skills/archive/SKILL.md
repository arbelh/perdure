---
name: archive
description: Export Claude Code session JSONLs (and Cursor chats and Grok CLI sessions, by id) to portable,
  human-readable markdown archives. Preserves raw dialogue, summarizes tool calls, strips operational noise.
  Archive the current session, a specific session id, or pass "all" to sweep every
  un-archived session in the project. Use at the end of a significant session,
  before /compact, before upgrading Claude Code, or when returning to a project
  after a gap.
argument-hint: "[session-id | current | all]"
---

# Archive Claude Code Sessions

Exports Claude Code's session transcripts from `~/.claude/projects/`, and
Cursor's chats (the editor's and its agent CLI's, also in Grok Build) from
`~/.cursor/projects/` by conversation id, and Grok CLI's sessions from
`~/.grok/agent-host/projects/` by session id; those transcripts keep no tool
results, and a chat from another workspace than the project is archived with
a warning. Under Codex or another agent there are none to read.

You are exporting session JSONL transcripts to self-contained markdown files under
`perdure/archives/`. Archives survive JSONL pruning, work without Claude Code, and
are readable by anyone with a text editor.

## Arguments

- `$1` — session UUID, `current` (or empty: auto-detect the current session), or
  **`all`** — sweep mode: archive every session in this project that doesn't have
  an archive yet.
- `--format brief|medium|verbose` — verbosity (default: `medium`)
- `--output <path>` — override the default archive path (single-session only)
- `--force` — sweep mode only: re-archive sessions that already have an archive

## Steps

### 1. Locate the export script

Use `${CLAUDE_PLUGIN_ROOT}/scripts/export-session.py` if the env var is set; else
the plugin checkout's root `scripts/export-session.py` (Codex keeps the whole
checkout) or `scripts/export-session.py` beside this SKILL.md (skills CLI); else:

```bash
# Claude Code's install manifest names the ACTIVE install. A bare
# `find ... | head -1` returns whichever path the filesystem yields first, and
# the plugin cache keeps every version ever installed — that can be an old one.
python3 -c "import json,pathlib;d=json.loads((pathlib.Path.home()/'.claude/plugins/installed_plugins.json').read_text());p=d.get('plugins',d);print(next(v[0]['installPath'] for k,v in p.items() if k.split('@')[0]=='perdure'))"
```

That prints the plugin's folder: then `SCRIPT_PATH=<that path>/scripts/export-session.py`.

If the script is not found, or none of `~/.claude/projects/`,
`~/.cursor/projects/` and `~/.grok/agent-host/projects/` exists (an agent other
than Claude Code, Cursor or Grok CLI), say that this skill reads Claude Code,
Cursor and Grok CLI transcripts and this host has none, and stop.

The project root is the nearest folder at or above `$PWD` holding `perdure/`
or `.git`, else `$PWD` (`archive_root` in `scripts/_paths.py`, the pre-compact
hook's rule). The search never goes above the home folder; outside it, it
stops below a folder another user owns or every user can write (such as
`/tmp`). When the root is the home folder and it holds no `perdure/`, do not
archive: say so, as the hook does. Perdure archives only into folders you
own, root included: the exporter refuses a project folder, `perdure/` or
`perdure/archives/` that another user owns or every user can write, and a
project under a folder where another user could rename it; say which, as
its message does. The commands below pass the root as
`--project-dir`, so a session in a subfolder archives where the hook does.

### 2a. Single session (default)

Determine the session id:
- `$1` is a UUID (36 chars with dashes) → use it: a Claude Code session id,
  a Cursor conversation id, or a Grok CLI session id (looked up after Claude
  Code's store, in that order).
- Empty or `current` → the calling session's id when it is known. Otherwise the
  most recently modified JSONL in `~/.claude/projects/<cwd-slug>/` (cwd-slug =
  `$PWD` with every character other than a letter or a digit replaced by `-`,
  as Claude Code names the folder); its filename stem is the id. That is a
  guess, which can pick another session open in this folder: say which id it
  picked. If its mtime is within the last 60s, note the session is still
  active and the archive reflects current state.

Run:

```bash
python3 "$SCRIPT_PATH" --session-id "$SESSION_ID" --project-dir "<project root>" --format "${FORMAT:-medium}"
```

Add `--output "$OUTPUT"` when the user passed it. In single-session mode the
script rewrites this session's archive in place (one file per session id) and
prints `Archive written: <path>`. `--output` writes to the path given,
overwriting whatever is there.

### 2b. Sweep mode (`$1` = `all`)

```bash
python3 "$SCRIPT_PATH" --sweep --project-dir "<project root>" --format "${FORMAT:-medium}" ${FORCE:+--force}
```

The script enumerates the JSONLs Claude Code filed under the root folder
(sessions started in a subfolder or a worktree, and Cursor's chats, are not
swept; archive those by id), skips sessions already archived
(matched by the full session id in the archive's header; by the 8-character
suffix only for an archive without one), archives the rest, and prints one line
each. Good moments
to sweep: returning to a project after a gap, before upgrading Claude Code, before
cold-storing a project. Not needed right after archiving the current session.

### 3. Report

```
✅ Archived
Path(s):  perdure/archives/session-<date>-<slug>-<short-id>.md  (one line per file in sweep mode)
Format:   <brief|medium|verbose>
Source:   ~/.claude/projects/<slug>/*.jsonl
```

## Commit policy

Archives are **gitignored by default** (the exporter scaffolds the scoped
`.gitignore` per the `commit-archives` preference) — transcripts can contain pasted
secrets and personal content, so committing them is an explicit opt-in with a
redaction pass. The preference is read once: when the first archive creates
`perdure/.gitignore`. To change it later, edit that file (`/perdure:health`
reports a mismatch). See `docs/RECORDS-CONVENTION.md` (also at
`references/RECORDS-CONVENTION.md` beside this SKILL.md in a skills-CLI install). Workflow files and ADRs are the
committed-by-default layer; archives are the privacy layer.

## Reference

| Format | Contents |
|--------|----------|
| `brief` | Dialogue prose only; tool calls elided |
| `medium` *(default)* | Dialogue + one-line tool summaries |
| `verbose` | Dialogue + tool summaries + truncated outputs |

Naming: `perdure/archives/session-<YYYY-MM-DD>-<slug>-<short-uuid>.md` (first
message date, session slug, first 8 UUID chars; a clash on those adds a number
before them).

Semantics: idempotent within a session (re-run regenerates from the larger JSONL);
per-session filenames never collide; the archive stands alone once written; the
JSONL remains the source of truth while it exists. Lines that do not parse are
skipped with a warning. In sweep mode a transcript that cannot be exported is
skipped with one stderr line; in single-session mode the run stops: relay the
error.

The `auto-archive-before-compact` preference runs this automatically via the
PreCompact hook.
