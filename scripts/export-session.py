#!/usr/bin/env python3
"""Export Claude Code session JSONL(s) to human-readable markdown archives.

Reads the raw transcript Claude Code stores at
~/.claude/projects/<cwd-slug>/<session-id>.jsonl and emits a portable markdown
file preserving the dialogue, with tool calls summarized and operational noise
stripped.

Cursor's chats (the editor's and its CLI's, in Cursor and in Grok Build) are
read too: --session-id takes a Cursor conversation id, looked up in
~/.cursor/projects/*/agent-transcripts/<id>/<id>.jsonl after Claude Code's
store, and --transcript takes a file. The format is told per file: Cursor's
lines are {"role": "user"|"assistant", "message": {"content": [...]}} and
{"type": "turn_ended", ...}, Claude Code's carry "type" user or assistant.
Cursor's transcript holds the dialogue and the tool calls, not the tools'
results; the archive's header says so. Its dates come from the lines'
timestamps when they carry any, else from the file's times. --sweep reads
Claude Code's store only.

Grok CLI's sessions (4.5.1) are kept in the same format under its own home:
$GROK_HOME/agent-host/projects/<folder>/agent-transcripts/<id>/<id>.jsonl,
GROK_HOME defaulting to ~/.grok (seen on Grok CLI 2.0.25: the transcript_path
its hook payloads carry). --session-id looks there after Cursor's store, and a
transcript under that store is archived with Grok CLI as its host. A user
message Grok adds itself, with no <user_query> and opening with a tag seen
on 2.0.25 (GROK_ADDED: the subagent types and the dynamic tools it states
again after a compaction), is not copied: one line gives its size, and it is
not counted as a user message. Any other form is kept.

Modes:
    Single session:  --session-id <uuid> [--output <path>]
                     [--transcript <file>] (the session id defaults to its name)
    Sweep project:   --sweep [--project-dir <path>] [--force]

Formats:
    brief    — prose only, tool calls elided entirely
    medium   — prose + one-line tool summaries (default)
    verbose  — prose + tool summaries + truncated outputs

Output path default: <project-root>/perdure/archives/session-<YYYY-MM-DD>-<slug>-<short-uuid>.md
    — or the archive already written for that session id, rewritten in place:
    one file per session, whatever its name says. An archive is that session's
    only when its **Session ID:** header names the same FULL id; another
    session's archive that shares the short id is kept, and the new one gets
    a numbered name (session-<date>-<slug>-2-<short-uuid>.md).
"""

from __future__ import annotations

import argparse
import errno
import importlib.util
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

# shared project paths: the transcript-folder slug (one definition with
# raw-index.py and the pre-compact hook)
_pa_spec = importlib.util.spec_from_file_location(
    "_paths", Path(__file__).resolve().parent / "_paths.py")
_pa = importlib.util.module_from_spec(_pa_spec)
_pa_spec.loader.exec_module(_pa)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PROJECTS_ROOT = Path.home() / ".claude" / "projects"
CURSOR_PROJECTS = Path.home() / ".cursor" / "projects"
GROK_PROJECTS = (Path(os.environ["GROK_HOME"]) if os.path.isabs(os.environ.get("GROK_HOME", ""))
                 else Path.home() / ".grok") / "agent-host" / "projects"
TOOL_OUTPUT_MAX_LINES = 3
TOOL_OUTPUT_MAX_CHARS = 240
COMMAND_MAX_CHARS = 120


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------

def project_slug(cwd: str | Path) -> str:
    """Convert a cwd to Claude Code's project directory slug.

    /Users/you/Dev/my_project.v2 -> -Users-you-Dev-my-project-v2

    Every character outside [A-Za-z0-9] becomes "-", not only "/": measured
    over 72 transcript directories (2026-09-15), `_` and `.` included. The
    rule lives in scripts/_paths.py, shared with raw-index.py and the hook.
    """
    return _pa.project_slug(cwd)


def projects_dir_for(cwd: str | Path) -> Path:
    return PROJECTS_ROOT / project_slug(cwd)


def safe_slug(slug) -> str:
    """The slug as a file name part: [A-Za-z0-9._-] kept, anything else "-";
    "unknown" for an empty result, "." or "..". A transcript's `slug` is its
    own text: "../../x" put the archive outside perdure/archives/ (2026-12-23)."""
    s = re.sub(r"[^A-Za-z0-9._-]", "-", str(slug))
    return s if s not in ("", ".", "..") else "unknown"


def archive_filename(session_id: str, slug: str, first_date: str, n: int = 1) -> str:
    """The archive's file name; n > 1 numbers a name another session's archive
    already holds (the short id stays last, where existing_archives reads it)."""
    short = session_id[:8]
    count = f"{n}-" if n > 1 else ""
    return f"session-{first_date}-{safe_slug(slug)}-{count}{short}.md"


_HEADER_ID = re.compile(r"^\*\*Session ID:\*\* `([^`\n]+)`", re.M)
# the characters a transcript's session id may bring into an archive's name and
# header: a UUID's, and those of Cursor's names (_paths.cursor_chat_name:
# encodeURIComponent's unreserved set, "%" written "_"). A lone surrogate or a
# NUL crashed the export; a newline or a backtick broke the header's read-back,
# so each export made a numbered twin (review, 2026-12-23).
ID_OK = re.compile(r"[A-Za-z0-9._~!*'()-]+")


def archive_session_id(path: Path) -> str | None:
    """The full session id an archive's header names (render_header's
    **Session ID:** line, within the first 4 KB), or None."""
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            head = f.read(4096)
    except OSError:
        return None
    m = _HEADER_ID.search(head)
    return m.group(1).strip() if m else None


# ---------------------------------------------------------------------------
# JSONL parsing
# ---------------------------------------------------------------------------

def iter_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    # errors="replace": a byte that is not UTF-8 costs its character, not the export
    with path.open("r", encoding="utf-8", errors="replace") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except (json.JSONDecodeError, RecursionError) as e:
                print(f"warning: JSONL parse error at line {line_no}: {e}",
                      file=sys.stderr)


def extract_text(content: Any) -> str:
    """Extract readable text from a message.content field.

    Content may be a str, a list of content blocks, or None.
    """
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                t = block.get("text", "")
                parts.append(t if isinstance(t, str) else "")
            elif isinstance(block, str):
                parts.append(block)
        return "\n".join(parts)
    return str(content)


def extract_tool_uses(content: Any) -> list[dict[str, Any]]:
    """Return tool_use blocks from an assistant message.content."""
    if not isinstance(content, list):
        return []
    return [b for b in content
            if isinstance(b, dict) and b.get("type") == "tool_use"]


def strip_system_reminders(text: str) -> str:
    """Remove <system-reminder>...</system-reminder> blocks from user text."""
    if not text or "<system-reminder>" not in text:
        return text
    out = []
    i = 0
    while i < len(text):
        start = text.find("<system-reminder>", i)
        if start == -1:
            out.append(text[i:])
            break
        out.append(text[i:start])
        end = text.find("</system-reminder>", start)
        if end == -1:
            break
        i = end + len("</system-reminder>")
    return "".join(out).strip()


# ---------------------------------------------------------------------------
# Tool summarization
# ---------------------------------------------------------------------------

def truncate(s: str, n: int) -> str:
    s = s.strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def summarize_tool_use(tu: dict[str, Any], fmt: str) -> str:
    """One-line markdown summary of a tool_use block."""
    name = tu.get("name", "?")
    inp = tu.get("input", {}) or {}

    def fmt_path(p: str) -> str:
        # Shorten home dir for readability
        home = str(Path.home())
        if p.startswith(home):
            p = "~" + p[len(home):]
        return f"`{p}`"

    if name == "Bash":
        cmd = truncate(inp.get("command", ""), COMMAND_MAX_CHARS)
        return f"*Ran:* `{cmd}`"
    if name == "Read":
        return f"*Read:* {fmt_path(inp.get('file_path', '?'))}"
    if name == "Write":
        path = fmt_path(inp.get("file_path", "?"))
        content = inp.get("content", "")
        lines = len(content.splitlines()) if content else 0
        return f"*Wrote:* {path} ({lines} lines)"
    if name == "Edit":
        return f"*Edited:* {fmt_path(inp.get('file_path', '?'))}"
    if name == "Grep":
        return f"*Searched:* `{truncate(inp.get('pattern', ''), 80)}`"
    if name == "Glob":
        return f"*Found files:* `{inp.get('pattern', '?')}`"
    if name == "Task":
        subtype = inp.get("subagent_type", "")
        desc = inp.get("description", "")
        return f"*Delegated to {subtype or 'agent'}:* {desc}"
    if name == "Skill":
        return f"*Invoked skill:* `/{inp.get('skill', '?')}`"
    if name == "WebFetch":
        return f"*Fetched:* {inp.get('url', '?')}"
    if name == "WebSearch":
        return f"*Web search:* \"{truncate(inp.get('query', ''), 80)}\""
    if name == "TodoWrite":
        todos = inp.get("todos", [])
        return f"*Updated todos* ({len(todos)} items)"
    if name == "NotebookEdit":
        return f"*Edited notebook:* {fmt_path(inp.get('notebook_path', '?'))}"
    if name == "ToolSearch":
        return f"*Tool search:* `{truncate(inp.get('query', ''), 80)}`"
    # MCP or other
    return f"*Tool:* `{name}`"


def summarize_cursor_tool_use(tu: dict[str, Any], fmt: str) -> str:
    """summarize_tool_use for a Cursor tool call: Shell is its Bash, a file
    may be named by `path`, and a value of an unexpected type never breaks
    the line."""
    name = tu.get("name") if isinstance(tu.get("name"), str) else "?"
    inp = tu.get("input") if isinstance(tu.get("input"), dict) else {}
    if "file_path" not in inp and isinstance(inp.get("path"), str):
        inp = dict(inp, file_path=inp["path"])
    try:
        return summarize_tool_use({"name": "Bash" if name == "Shell" else name, "input": inp}, fmt)
    except Exception:
        return f"*Tool:* `{name}`"


def summarize_tool_result(content: Any, fmt: str) -> str | None:
    """Short markdown of a tool result, if worth showing (verbose mode only)."""
    if fmt != "verbose":
        return None
    text = extract_text(content)
    if not text.strip():
        return None
    lines = text.splitlines()[:TOOL_OUTPUT_MAX_LINES]
    snippet = "\n".join(lines)
    snippet = truncate(snippet, TOOL_OUTPUT_MAX_CHARS)
    return f"> {snippet}"


# ---------------------------------------------------------------------------
# Session metadata
# ---------------------------------------------------------------------------

def collect_metadata(messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Scan messages once to build header metadata."""
    session_id = ""
    cwd = ""
    git_branch = ""
    slug = "unknown"
    first_ts = ""
    last_ts = ""
    user_count = 0
    assistant_count = 0
    tool_counter: Counter[str] = Counter()
    compactions = 0
    has_in_progress_marker = False

    for msg in messages:
        t = msg.get("type")
        ts = msg.get("timestamp", "")
        if ts:
            if not first_ts or ts < first_ts:
                first_ts = ts
            if ts > last_ts:
                last_ts = ts
        session_id = msg.get("sessionId", session_id) or session_id
        cwd = msg.get("cwd", cwd) or cwd
        git_branch = msg.get("gitBranch", git_branch) or git_branch
        slug = msg.get("slug", slug) or slug

        if msg.get("isCompactSummary"):
            compactions += 1

        if t == "user":
            inner = msg.get("message", {}) or {}
            content = inner.get("content", "")
            text = extract_text(content)
            # Count as "user" only if there's real text (skip tool-result-only)
            if isinstance(content, list) and not any(
                isinstance(b, dict) and b.get("type") == "text"
                for b in content
            ):
                # pure tool_result message
                pass
            elif strip_system_reminders(text).strip():
                user_count += 1
        elif t == "assistant":
            assistant_count += 1
            inner = msg.get("message", {}) or {}
            for tu in extract_tool_uses(inner.get("content", [])):
                tool_counter[tu.get("name", "?")] += 1

    return {
        "session_id": session_id,
        "cwd": cwd,
        "git_branch": git_branch,
        # 2.1.270 transcripts carry no slug field (measured 2026-09-15); name the
        # archive after the project directory instead of "unknown"
        "slug": slug if slug != "unknown" else (project_slug(Path(cwd).name) if cwd else "unknown"),
        "first_ts": first_ts,
        "last_ts": last_ts,
        "user_count": user_count,
        "assistant_count": assistant_count,
        "tool_counter": tool_counter,
        "compactions": compactions,
    }


def is_cursor_transcript(messages: list[Any]) -> bool:
    """True for Cursor's transcript format: lines {"role", "message":
    {"content": [...]}} without a "type", and {"type": "turn_ended"}. A line
    with Claude Code's "type" user or assistant makes it Claude Code's."""
    cursor = False
    for m in messages:
        if not isinstance(m, dict):
            continue
        t = m.get("type")
        if t in ("user", "assistant"):
            return False
        if t == "turn_ended" or (t is None and m.get("role") in ("user", "assistant")
                                 and isinstance(m.get("message"), dict)):
            cursor = True
    return cursor


def cursor_lines(messages: list[Any]) -> Iterator[dict[str, Any]]:
    """Cursor's dialogue lines: a role of user or assistant and a message object."""
    for m in messages:
        if isinstance(m, dict) and m.get("type") is None and m.get("role") in ("user", "assistant") \
                and isinstance(m.get("message"), dict):
            yield m


_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                       "nov", "dec"), 1)}
# Cursor opens a user message with <timestamp>Monday, Dec 21, 2026, 10:06 PM (UTC-8)</timestamp>
_CURSOR_TS = re.compile(
    r"<timestamp>\s*(?:[A-Za-z]+,\s*)?([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4}),?\s+(\d{1,2}):(\d{2})(?::(\d{2}))?"
    r"\s*([AaPp])\.?[Mm]\.?\s*\(\s*(?:UTC|GMT)\s*(?:([+-])(\d{1,2})(?::?(\d{2}))?)?\s*\)\s*</timestamp>")
_CURSOR_WRAP = re.compile(r"<(timestamp|message_address)>.*?</\1>", re.S)
_CURSOR_QUERY = re.compile(r"</?user_query>")


def cursor_timestamp(text: Any) -> datetime | None:
    """The first <timestamp> of a Cursor user message, as a datetime in its own
    offset; None when there is none or it does not parse."""
    m = _CURSOR_TS.search(text) if isinstance(text, str) else None
    mon = _MONTHS.get(m.group(1)[:3].lower()) if m else None
    if mon is None or not 1 <= int(m.group(4)) <= 12:
        return None
    try:
        hour = int(m.group(4)) % 12 + (12 if m.group(7).lower() == "p" else 0)
        off = timedelta(hours=int(m.group(9) or 0), minutes=int(m.group(10) or 0))
        return datetime(int(m.group(3)), mon, int(m.group(2)), hour, int(m.group(5)), int(m.group(6) or 0),
                        tzinfo=timezone(-off if m.group(8) == "-" else off))
    except (ValueError, OverflowError):
        return None


def cursor_user_text(content: Any) -> str:
    """A Cursor user message's text without the wrappers Cursor adds: its
    <timestamp> and <message_address> elements go, and <user_query>'s tags."""
    return _CURSOR_QUERY.sub("", _CURSOR_WRAP.sub("", extract_text(content))).strip()


def cursor_chat_folder(jsonl_path: Path) -> str | None:
    """Cursor's folder for the chat's workspace, from the transcript's place
    (~/.cursor/projects/<folder>/agent-transcripts/<name>/<name>.jsonl), or
    None for a file elsewhere."""
    parts = Path(jsonl_path).parts
    if len(parts) >= 5 and parts[-3] == "agent-transcripts" and parts[-1] == parts[-2] + ".jsonl":
        return parts[-4]
    return None


def in_grok_store(jsonl_path: Path) -> bool:
    """True when the transcript's real path lies in Grok CLI's store."""
    try:
        return os.path.realpath(jsonl_path).startswith(os.path.realpath(GROK_PROJECTS) + os.sep)
    except (OSError, ValueError):
        return False


# The tags a user message Grok CLI adds itself opens with, as seen on 2.0.25: the
# subagent types, models and dynamic tools it states again after a compaction
GROK_ADDED = ("available_subagent_types", "available_subagent_models", "dynamic_tools", "dynamic_tool_namespaces")


def grok_context(content: Any) -> int:
    """The size of a user message Grok CLI adds itself (text with no
    <user_query> that opens with one of GROK_ADDED's tags), else 0. Only the
    tags seen are matched: a message in a form not seen yet is kept, never
    dropped (the review of 89a8608)."""
    text = extract_text(content).strip()
    if "<user_query>" in text or not any(text.startswith(f"<{tag}>") for tag in GROK_ADDED):
        return 0
    return len(text)


def collect_cursor_metadata(messages: list[Any], jsonl_path: Path, project_dir: Path,
                            session_id: str | None, aliases=(), grok: bool = False) -> dict[str, Any]:
    """collect_metadata for a Cursor transcript. The id is the one asked for,
    as Cursor writes it in its file names, else the file's name; the name the
    project folder's, as for a Claude Code transcript without a slug. Dates
    come from the user messages' <timestamp>s, each in its own offset, else
    from the file's times. `elsewhere` when the chat's Cursor folder is not
    exactly project_dir's (project_dir and its aliases, the paths it was given
    as, compared by Cursor's slug). Exact only: Cursor's slug maps "/" and "-"
    alike, so a subfolder and a sibling such as foo/bar and foo-bar share a
    prefix; a chat from a subfolder is reported as elsewhere, never a sibling's
    as this project's."""
    stamps = [t for t in (cursor_timestamp(extract_text(m["message"].get("content")))
                          for m in cursor_lines(messages) if m["role"] == "user") if t is not None]
    file_times = not stamps
    if file_times:
        st = jsonl_path.stat()
        first_ts = datetime.fromtimestamp(getattr(st, "st_birthtime", st.st_mtime), timezone.utc).isoformat()
        last_ts = datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat()
    else:
        first_ts, last_ts = min(stamps).isoformat(), max(stamps).isoformat()
    folder = cursor_chat_folder(jsonl_path)
    own = set()
    for d in (project_dir, *aliases):
        o = _pa.cursor_slug(d)
        own.update((o, o[len("private-"):] if o.startswith("private-") else o))   # macOS /tmp, /var
    elsewhere = folder is not None and not any(folder == o for o in own if o)
    user_count = assistant_count = 0
    tool_counter: Counter[str] = Counter()
    for m in cursor_lines(messages):
        content = m["message"].get("content")
        if m["role"] == "user":
            if strip_system_reminders(cursor_user_text(content)).strip() and not (grok and grok_context(content)):
                user_count += 1
        else:
            assistant_count += 1
            for tu in extract_tool_uses(content):
                name = tu.get("name")
                tool_counter[name if isinstance(name, str) else "?"] += 1
    name = project_slug(project_dir.name) if project_dir.name else "unknown"
    return {
        "session_id": (_pa.cursor_chat_name(session_id) if session_id else None) or jsonl_path.stem,
        "cwd": str(project_dir),
        "slug": name,
        "first_ts": first_ts,
        "last_ts": last_ts,
        "file_times": file_times,
        "chat_folder": folder,
        "elsewhere": elsewhere,
        "user_count": user_count,
        "assistant_count": assistant_count,
        "tool_counter": tool_counter,
        "grok": grok,
    }


def format_ts(ts: str) -> str:
    """Format ISO timestamp for display. Returns '' if unparseable."""
    if not ts:
        return ""
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return ts


def date_only(ts: str) -> str:
    if not ts:
        return "unknown"
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return "unknown"


# ---------------------------------------------------------------------------
# Markdown rendering
# ---------------------------------------------------------------------------

def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024
    return f"{n:.1f} TB"


def render_header(meta: dict[str, Any], jsonl_path: Path, fmt: str) -> str:
    tool_total = sum(meta["tool_counter"].values())
    tool_breakdown = ", ".join(
        f"{name}: {n}"
        for name, n in meta["tool_counter"].most_common()
    ) or "none"
    jsonl_size = jsonl_path.stat().st_size if jsonl_path.exists() else 0

    return (
        f"# Session Archive: {meta['slug']}\n"
        f"\n"
        f"**Session ID:** `{meta['session_id']}`  \n"
        f"**Date range:** {format_ts(meta['first_ts'])} → {format_ts(meta['last_ts'])}  \n"
        f"**Working directory:** `{meta['cwd']}`  \n"
        f"**Git branch:** `{meta['git_branch'] or 'unknown'}`  \n"
        f"**Messages:** {meta['user_count']} user / {meta['assistant_count']} assistant  \n"
        f"**Tool calls:** {tool_total} ({tool_breakdown})  \n"
        f"**Compactions:** {meta['compactions']}  \n"
        f"**Format:** {fmt}  \n"
        f"**Source:** `{jsonl_path}` ({human_size(jsonl_size)})  \n"
        f"**Exported:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n"
        f"\n"
        f"---\n"
    )


def render_cursor_header(meta: dict[str, Any], jsonl_path: Path, fmt: str) -> str:
    """render_header for a Cursor transcript: the same lines where Cursor's
    transcript has the facts, and a line saying what it does not keep."""
    tool_total = sum(meta["tool_counter"].values())
    tool_breakdown = ", ".join(f"{name}: {n}" for name, n in meta["tool_counter"].most_common()) or "none"
    jsonl_size = jsonl_path.stat().st_size if jsonl_path.exists() else 0
    when = " (the transcript file's times: no message carries one)" if meta["file_times"] else ""
    whose, host = ("Grok's", "Grok CLI") if meta.get("grok") else ("Cursor's", "Cursor (or Grok Build)")
    project = f"**Project:** `{meta['cwd']}`  \n"
    if meta["chat_folder"] and meta["elsewhere"]:      # exported by hand into another project
        project = (f"**Project:** `{meta['chat_folder']}` ({whose} folder name for the chat's workspace)  \n"
                   f"**Exported into:** `{meta['cwd']}`  \n")
    elif meta["chat_folder"]:
        project += f"**Chat's workspace:** `{meta['chat_folder']}` ({whose} folder name)  \n"
    return (
        f"# Session Archive: {meta['slug']}\n"
        f"\n"
        f"**Session ID:** `{meta['session_id']}`  \n"
        f"**Host:** {host}. Its transcript keeps the dialogue and the tool calls, "
        f"not the tools' results, so this archive has none  \n"
        f"**Date range:** {format_ts(meta['first_ts'])} → {format_ts(meta['last_ts'])}{when}  \n"
        f"{project}"
        f"**Messages:** {meta['user_count']} user / {meta['assistant_count']} assistant  \n"
        f"**Tool calls:** {tool_total} ({tool_breakdown})  \n"
        f"**Format:** {fmt}  \n"
        f"**Source:** `{jsonl_path}` ({human_size(jsonl_size)})  \n"
        f"**Exported:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n"
        f"\n"
        f"---\n"
    )


def render_user_message(msg: dict[str, Any]) -> str | None:
    inner = msg.get("message", {}) or {}
    content = inner.get("content", "")

    # Skip pure tool-result messages
    if isinstance(content, list):
        has_text = any(
            isinstance(b, dict) and b.get("type") == "text"
            for b in content
        )
        if not has_text:
            return None

    text = extract_text(content)

    # Compaction markers get special treatment
    if msg.get("isCompactSummary"):
        ts = format_ts(msg.get("timestamp", ""))
        stripped = strip_system_reminders(text).strip()
        return (
            f"\n---\n"
            f"\n### ── Context compacted at {ts} ──\n"
            f"\n"
            f"<details>\n<summary>Compaction summary (click to expand)</summary>\n\n"
            f"{stripped}\n\n"
            f"</details>\n"
            f"\n---\n"
        )

    cleaned = strip_system_reminders(text).strip()
    if not cleaned:
        return None

    ts = format_ts(msg.get("timestamp", ""))
    ts_suffix = f" ({ts})" if ts else ""
    # Indent user text as blockquote for visual distinction
    quoted = "\n".join(f"> {line}" if line else ">" for line in cleaned.splitlines())
    return f"\n**User{ts_suffix}:**\n\n{quoted}\n"


def render_assistant_message(msg: dict[str, Any], fmt: str, summarize=summarize_tool_use) -> str | None:
    inner = msg.get("message", {}) or {}
    content = inner.get("content", [])
    text = extract_text(content).strip()
    tool_uses = extract_tool_uses(content)

    if not text and not tool_uses:
        return None

    parts = ["\n**Assistant:**\n"]
    if text:
        parts.append(f"\n{text}\n")

    if tool_uses and fmt != "brief":
        tool_lines = [summarize(tu, fmt) for tu in tool_uses]
        parts.append("\n" + "\n".join(tool_lines) + "\n")

    return "".join(parts)


def render_messages(messages: list[dict[str, Any]], fmt: str) -> str:
    out: list[str] = []
    for msg in messages:
        t = msg.get("type")
        if t == "user":
            rendered = render_user_message(msg)
            if rendered:
                out.append(rendered)
        elif t == "assistant":
            rendered = render_assistant_message(msg, fmt)
            if rendered:
                out.append(rendered)
        # Skip queue-operation, system, etc.
    return "".join(out)


def render_footer(meta: dict[str, Any]) -> str:
    return (
        "\n---\n"
        "\n*Archive generated by `perdure` "
        f"v1.5 (export-session.py).*  \n"
        f"*Source of truth: `{meta['cwd']}/.claude/projects/` JSONL transcript.*\n"
    )


def render_cursor_messages(messages: list[Any], fmt: str, grok: bool = False) -> str:
    """The dialogue of a Cursor transcript; turn_ended and other typed lines
    are skipped. A user line reads as Claude Code's does, without Cursor's
    wrappers, stamped with its own <timestamp>. grok: a message Grok CLI adds
    itself (grok_context) is one line with its size."""
    out: list[str] = []
    for msg in cursor_lines(messages):
        if msg["role"] == "user" and grok and grok_context(msg["message"].get("content")):
            out.append(f"\n**User:** _(context Grok added, {grok_context(msg['message'].get('content')):,} "
                       "characters; not archived)_\n")
            continue
        if msg["role"] == "user":
            content = msg["message"].get("content")
            ts = cursor_timestamp(extract_text(content))
            line = {"message": {"content": cursor_user_text(content)}}
            if ts is not None:
                line["timestamp"] = ts.isoformat()
            rendered = render_user_message(line)
        else:
            rendered = render_assistant_message(msg, fmt, summarize=summarize_cursor_tool_use)
        if rendered:
            out.append(rendered)
    return "".join(out)


def render_cursor_footer(jsonl_path: Path, grok: bool = False) -> str:
    return (
        "\n---\n"
        "\n*Archive generated by `perdure` "
        f"v1.5 (export-session.py).*  \n"
        f"*Source of truth: the {'Grok CLI' if grok else 'Cursor'} transcript `{jsonl_path}`.*\n"
    )


def write_atomic(path: Path, text: str) -> None:
    """text to path through a temporary file beside it and a rename, so a run
    stopped mid-write (a Cursor hook past its timeout) leaves the old archive
    or the new one, never half of one. A new file gets the mode write_text
    would give it; an existing one keeps its own."""
    try:
        mode = path.stat().st_mode & 0o7777 if not path.is_symlink() else None
    except OSError:
        mode = None
    tmp = path.parent / f".{path.name}.{os.getpid()}.{os.urandom(4).hex()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(text.encode("utf-8", errors="replace"))     # a lone surrogate becomes "?"
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Main operations
# ---------------------------------------------------------------------------

class Refused(RuntimeError):
    """A refusal: main() prints it as one line and exits 1."""


def check_archive_dir(project_dir: Path):
    """Refuse an archive folder a link would move: perdure/, perdure/archives/
    or perdure/.gitignore a link, or the archive folder resolving anywhere but
    <project, resolved>/perdure/archives (as the close gate checks the HANDOFF
    page). Run before anything is created there, and again after. Since 4.5.1
    also what _paths.py's archive_dir_refusal refuses (Windows unchanged): the
    project folder, perdure/ or perdure/archives/ writable by every user, such
    as /tmp, where another user could plant one to collect archives or a link
    at an archive's name; the project folder, perdure/ or perdure/archives/
    another user owns; a folder above the project another user owns or that
    its group or every user can write without the sticky bit. Root included.
    Returns (real path, (st_dev, st_ino)) of the project folder, resolved
    once here: publish_archive opens exactly that path and refuses another
    folder found there (ident None when it cannot be read)."""
    real = os.path.realpath(project_dir)            # resolved once: the write opens exactly this path
    try:
        st = os.stat(real)
        ident = (st.st_dev, st.st_ino)
    except OSError:
        ident = None
    pd = project_dir / "perdure"
    for p in (pd, pd / "archives", pd / ".gitignore"):
        if p.is_symlink():
            raise Refused(f"{p} is a link; not writing archives through it")
    bad = _pa.archive_dir_refusal(real)
    if bad:
        raise Refused(bad[1])
    want = os.path.join(real, "perdure", "archives")
    if os.path.realpath(pd / "archives") != want:
        raise Refused(f"{pd / 'archives'} does not resolve to {want}; not writing archives there")
    return real, ident


def export_session(
    jsonl_path: Path,
    output_path: Path | None,
    fmt: str,
    project_dir: Path,
    session_id: str | None = None,
    aliases=(),
    project_ident=None,
) -> Path:
    """Export a single JSONL to markdown. Returns the output path. session_id
    names a Cursor transcript's session (its lines carry none); Claude Code's
    transcript names its own. aliases: other spellings of project_dir (as
    given, unresolved), to tell whether a Cursor chat belongs to it."""
    messages = list(iter_jsonl(jsonl_path))
    if not messages:
        raise RuntimeError(f"No messages in {jsonl_path}")

    cursor = is_cursor_transcript(messages)
    grok = cursor and in_grok_store(jsonl_path)
    meta = collect_cursor_metadata(messages, jsonl_path, project_dir, session_id, aliases, grok=grok) if cursor \
        else collect_metadata(messages)
    if cursor and meta["elsewhere"]:
        print(f"warning: this chat is from {'Grok' if grok else 'Cursor'}'s workspace folder {meta['chat_folder']}, not "
              f"{project_dir}; archiving it there anyway (--project-dir names another project)",
              file=sys.stderr)
    if cursor:
        def render() -> str:
            return (render_cursor_header(meta, jsonl_path, fmt) + render_cursor_messages(messages, fmt, grok=grok)
                    + render_cursor_footer(jsonl_path, grok=grok))
    else:
        def render() -> str:
            return render_header(meta, jsonl_path, fmt) + render_messages(messages, fmt) + render_footer(meta)
    if not output_path:
        archive_dir = project_dir / "perdure" / "archives"
        real, ident = check_archive_dir(project_dir)
        if project_ident is not None:              # the hook resolved it once: that exact path, that folder
            real, ident = str(project_dir), project_ident
        # the name and the header carry the transcript's session id: refused before anything is created
        # unless it holds only a UUID's characters and those of Cursor's names (ID_OK)
        if meta["session_id"] and not (isinstance(meta["session_id"], str) and ID_OK.fullmatch(meta["session_id"])):
            raise Refused(f"the transcript's session id {str(meta['session_id'])[:40]!r} has characters an archive's "
                          "name cannot carry; not archiving it")

        def name_for(n: int) -> str:
            return archive_filename(meta["session_id"], meta["slug"], date_only(meta["first_ts"]), n)
        # ONE archive per session id: a session's name can change between
        # exports (the transcript's `slug` field appears mid-session, measured
        # 2026-10-02: one session held two archive names), so an existing
        # archive for this id is rewritten in place instead of gaining a twin.
        # Matched on the FULL id in its header: two sessions can share the
        # short id the name carries, and the other one's archive is kept.
        sid = meta["session_id"] or jsonl_path.stem
        if _pa.anchored_writes():
            return publish_archive(project_dir, real, ident, sid, name_for, render(), cursor)
        # Windows: by path, as before 4.5.1 (no O_NOFOLLOW for folders, no dir_fd)
        output_path = existing_archive_for(archive_dir, sid)
        if output_path is None:
            output_path = archive_dir / name_for(1)
            n = 1
            # the name is taken (another session sharing the short id, the
            # same day and slug): number it rather than overwrite that archive
            while output_path.exists() or output_path.is_symlink():
                if cursor and output_path.is_file() and not output_path.is_symlink() \
                        and archive_session_id(output_path) == sid:
                    break         # another run for this chat wrote it just now: the same archive
                n += 1
                output_path = archive_dir / name_for(n)
        # the final name must name a file in archive_dir itself, checked before anything is created
        if os.path.dirname(os.path.abspath(output_path)) != os.path.abspath(archive_dir):
            raise Refused(f"the archive's name would put it outside {archive_dir}; not writing it")
        _gi = archive_dir.parent / ".gitignore"
        if not _gi.exists():
            archive_dir.parent.mkdir(parents=True, exist_ok=True)
            try:
                # created, never opened through a link or over a file made in between
                _fd = os.open(_gi, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
                with os.fdopen(_fd, "wb") as _f:
                    _f.write(gitignore_body().encode("utf-8"))
            except OSError:
                pass
        archive_dir.mkdir(parents=True, exist_ok=True)
        check_archive_dir(project_dir)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    # through a temporary file and a rename: a link at the name is replaced,
    # never written through (the security review of 3eaca1a)
    write_atomic(output_path, render())
    return output_path


def gitignore_body() -> str:
    """The perdure/.gitignore the first archive writes, per commit-archives."""
    body = ("# perdure records root (ADR-010). Committed: workflows/, decisions/.\n"
            "# Local by default (opt in explicitly before committing):\narchives/\nruns/\n")
    try:
        pp = Path.home() / ".claude" / "perdure-preferences.json"
        if pp.exists():
            if json.loads(pp.read_text(encoding="utf-8")).get("preferences", {}).get("commit-archives") is True:
                body = ("# perdure records root (ADR-010). All records committed (commit-archives: true).\n"
                        "# Scratch only:\nruns/.last-spawn.json\n")
    except Exception:
        pass
    return body


ARCHIVE_LOCK_WAIT_S = 20.0   # how long an export waits for another export of the same archive folder


def lock_folder():
    """A descriptor on the user's private lock folder, ~/.claude/perdure-locks/
    (made 0700 when missing; ~/.claude itself is never made), opened without
    following a link and used only when it is a folder this user owns that no
    one else can read, write or enter; else None. HOME unset: None."""
    import stat
    home = os.environ.get("HOME", "")
    if not os.path.isabs(home):
        return None
    path = os.path.join(home, ".claude", "perdure-locks")
    try:
        os.mkdir(path, 0o700)
    except FileExistsError:
        pass
    except OSError:
        return None
    try:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o077:
            return fd
    except OSError:
        pass
    os.close(fd)
    return None


def hold_archive_lock(afd: int):
    """An flock that makes the exports into one archives/ folder choose a name
    and publish one at a time: a descriptor holding it (released when
    closed), or None, and the export goes on without it. The lock file lives
    in the user's private lock folder (lock_folder), named from the archives
    folder's identity, archive-<st_dev>-<st_ino>.lock, so no file appears in
    the repository; it is made 0600 through that folder's descriptor
    (O_NOFOLLOW, O_CREAT, never O_TRUNC) and used only when it is a regular
    file of this user's that no one else can read or write. Neither a lock
    busy past ARCHIVE_LOCK_WAIT_S nor an unusable one refuses the archive
    (two security reviews of 67721eb: a lock others could hold refused every
    archive): publication stays correct without it, a new archive by a link
    that never overwrites, this session's by a rename of its own file."""
    try:
        import fcntl
        import stat
        import time
    except ImportError:
        return None
    lfd = lock_folder()
    if lfd is None:
        return None
    try:
        ast = os.fstat(afd)
        name = f"archive-{ast.st_dev}-{ast.st_ino}.lock"
        give_up = time.monotonic() + 1.0
        while True:
            try:
                fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0), 0o600,
                             dir_fd=lfd)
                break
            except FileNotFoundError:     # macOS, a first create relative to a folder fd racing another (open_lock's note)
                if time.monotonic() >= give_up:
                    return None
                time.sleep(0.002)
    except OSError:
        return None
    finally:
        os.close(lfd)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            os.close(fd)
            return None
        deadline = time.monotonic() + ARCHIVE_LOCK_WAIT_S
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return fd
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.02)
            except OSError:
                break
    except BaseException:
        os.close(fd)
        raise
    os.close(fd)
    return None

def session_archive_at(afd: int, name: str, session_id: str):
    """(mtime, name) when `name` in the archives/ folder afd is a regular file
    of this user's whose header names this FULL session id
    (archive_session_id's reading), opened without following a link; else
    None. A file another user owns is never this session's archive, so it is
    never replaced (a fourth security review)."""
    import stat
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0), dir_fd=afd)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
            return None
        head = os.read(fd, 16384).decode("utf-8", errors="replace")[:4096]
    except OSError:
        return None
    finally:
        os.close(fd)
    m = _HEADER_ID.search(head)
    return (st.st_mtime, name) if m and m.group(1).strip() == session_id else None


def existing_archive_at(afd: int, session_id: str) -> str | None:
    """existing_archive_for read through the archives/ folder's descriptor:
    the name of this session's archive (session-*-<id8>.md whose header names
    the FULL id, the most recently written of several), or None."""
    short = session_id[:8]
    if len(short) != 8:
        return None
    hits = []
    for n in os.listdir(afd):
        if n.startswith("session-") and n.endswith(f"-{short}.md") and len(n) >= len("session-") + len(short) + 4:
            hit = session_archive_at(afd, n, session_id)
            if hit:
                hits.append(hit)
    return max(hits)[1] if hits else None


# os.link's errors on a filesystem without hard links (exFAT, SMB, some FUSE mounts; Gemini's review of 9b4d9ce)
NO_HARD_LINKS = {errno.EPERM, errno.EXDEV, errno.ENOSYS, getattr(errno, "ENOTSUP", -1),
                 getattr(errno, "EOPNOTSUPP", -1)}


def write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]


def keep_mode(afd: int, name: str, fd: int) -> bool:
    """Give fd the mode of the regular file `name` in afd, less group and other
    write (0o022 cleared, every other bit kept). False when `name` is gone (a
    concurrent unlink); True otherwise, a file that is not regular leaving
    fd's own mode."""
    import stat
    try:
        st = os.stat(name, dir_fd=afd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    if stat.S_ISREG(st.st_mode):
        os.fchmod(fd, stat.S_IMODE(st.st_mode) & ~0o022)
    return True


def create_exclusive(afd: int, name: str, data: bytes) -> None:
    """Publish a new archive where os.link cannot: created only when the name
    is free (O_CREAT | O_EXCL | O_NOFOLLOW, 0o644), written, fsynced; a name
    taken raises FileExistsError, and nothing is ever renamed onto a new name.
    A write that fails removes the half-written file."""
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=afd)
    try:
        write_all(fd, data)
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        try:
            os.unlink(name, dir_fd=afd)
        except OSError:
            pass
        raise
    os.close(fd)


def publish_archive(project_dir: Path, real: str, ident, session_id: str, name_for, text: str, cursor: bool) -> Path:
    """Write the archive through folder descriptors (Codex's pre-release
    review of 7688847): the project folder opened at the real path
    check_archive_dir resolved and refused unless it is still the folder it
    checked (ident), then perdure/ and perdure/archives/ one folder at a time,
    never through a link, each this user's and not writable by every user
    once open (_paths.open_archive_folders), so a folder swapped after the
    checks cannot move the archive. Under hold_archive_lock when it can be
    held: this session's archive, when there is one, is replaced by a rename;
    a new one is published with a link that never overwrites, and a name
    another session took (sessions sharing the short id, the date and the
    slug) moves on to the next number. The .gitignore is created only as a
    new file in perdure/. Returns the path."""
    import stat
    try:
        pfd, afd = _pa.open_archive_folders(real, ident)
    except _pa.ArchiveFolderError as e:
        raise Refused(str(e))
    except OSError as e:
        raise Refused(f"{project_dir / 'perdure' / 'archives'} cannot be opened as a folder, not through a link "
                      f"({e.strerror}); not writing archives there")
    tmp = lock = None
    try:
        try:
            gfd = os.open(".gitignore", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o666, dir_fd=pfd)
            with os.fdopen(gfd, "wb") as f:
                f.write(gitignore_body().encode("utf-8"))
        except OSError:
            pass
        lock = hold_archive_lock(afd)
        existing = existing_archive_at(afd, session_id)
        data = text.encode("utf-8", errors="replace")      # a lone surrogate becomes "?"
        tmp = f".archive.{os.getpid()}.{os.urandom(4).hex()}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o666, dir_fd=afd)
        try:
            if existing is not None:
                keep_mode(afd, existing, fd)
            write_all(fd, data)
        finally:
            os.close(fd)
        if existing is not None:
            os.replace(tmp, existing, src_dir_fd=afd, dst_dir_fd=afd)
            tmp = None
            return project_dir / "perdure" / "archives" / existing
        n, linkable = 1, True
        while True:
            name = name_for(n)
            if not name or os.sep in name or name in (".", ".."):
                raise Refused(f"the archive's name {name!r} would leave the archive folder; not writing it")
            try:
                if linkable:
                    os.link(tmp, name, src_dir_fd=afd, dst_dir_fd=afd, follow_symlinks=False)
                else:
                    create_exclusive(afd, name, data)
                return project_dir / "perdure" / "archives" / name
            except FileExistsError:
                if cursor and session_archive_at(afd, name, session_id):   # a regular file, opened without a link
                    tfd = os.open(tmp, os.O_WRONLY | os.O_NOFOLLOW, dir_fd=afd)
                    try:
                        if not keep_mode(afd, name, tfd):
                            continue                      # unlinked meanwhile: try this name again
                    finally:
                        os.close(tfd)
                    os.replace(tmp, name, src_dir_fd=afd, dst_dir_fd=afd)   # another run for this chat wrote it just now
                    tmp = None
                    return project_dir / "perdure" / "archives" / name
                n += 1
                if n > 10000:
                    raise Refused("no free archive name; not writing it")
            except OSError as e:
                if linkable and e.errno in NO_HARD_LINKS:
                    linkable = False                      # this filesystem has none: create the names exclusively
                    continue
                raise
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp, dir_fd=afd)
            except OSError:
                pass
        if lock is not None:
            os.close(lock)
        os.close(pfd)
        os.close(afd)

def check_session_id(session_id: str) -> None:
    """Refuse an id that is not a plain name before it goes into a path and a
    glob: a "/" or "\\", "..", a glob character, a NUL or a leading "-". "*"
    exported any session, an absolute path read a file outside the stores
    (2026-12-23). Claude Code's ids are UUIDs, Cursor's UUID-like."""
    if not session_id or session_id.startswith("-") or ".." in session_id \
            or any(c in session_id for c in "/\\*?[]\0"):
        raise Refused(f"--session-id {session_id[:80]!r} is not a session id (a path, a wildcard, "
                      "'..' or a leading '-'); give the id itself, or the file with --transcript")


def find_jsonl_for_session(session_id: str, project_dir: Path) -> Path:
    """Locate the JSONL file for a given session ID, searching project dir first."""
    check_session_id(session_id)
    slug = project_slug(project_dir)
    candidate = PROJECTS_ROOT / slug / f"{session_id}.jsonl"
    if candidate.exists():
        return candidate
    # Fall back: scan all project dirs
    for p in PROJECTS_ROOT.glob(f"*/{session_id}.jsonl"):
        return p
    # Then Cursor's chats (the editor's and its CLI's), by conversation id, named
    # as Cursor names them; a link out of ~/.cursor/projects is not followed
    name = _pa.cursor_chat_name(session_id)
    if name is not None and CURSOR_PROJECTS.is_dir():
        store = os.path.realpath(CURSOR_PROJECTS)
        for d in sorted(CURSOR_PROJECTS.iterdir()):
            real = os.path.realpath(d / "agent-transcripts" / name / f"{name}.jsonl")
            if real.startswith(store + os.sep) and os.path.isfile(real):
                return Path(real)
    # then Grok CLI's sessions, kept the same way in its own store (4.5.1)
    if name is not None and GROK_PROJECTS.is_dir():
        store = os.path.realpath(GROK_PROJECTS)
        for d in sorted(GROK_PROJECTS.iterdir()):
            real = os.path.realpath(d / "agent-transcripts" / name / f"{name}.jsonl")
            if real.startswith(store + os.sep) and os.path.isfile(real):
                return Path(real)
    raise FileNotFoundError(
        f"No JSONL found for session {session_id} under {PROJECTS_ROOT}, {CURSOR_PROJECTS} or {GROK_PROJECTS}"
    )


def existing_archive_for(archive_dir: Path, session_id: str) -> Path | None:
    """The archive already written for this session id, or None.

    Found by the short id the file name ends with (``session-*-<id8>.md``),
    and taken only when its **Session ID:** header names this FULL id: two
    sessions can share the first 8 characters, and matching on the name
    alone rewrote the other session's archive (4.3.0). Regular files only.
    When an older run left several names for one id, the most recently
    written is the one rewritten (ties by name, so the choice is stable)."""
    short = session_id[:8]
    if len(short) != 8 or not archive_dir.is_dir():
        return None
    hits = []
    for f in archive_dir.glob(f"session-*-{short}.md"):
        try:
            if f.is_file() and not f.is_symlink() and archive_session_id(f) == session_id:
                hits.append((f.stat().st_mtime, f.name, f))
        except OSError:
            continue
    return max(hits)[2] if hits else None


def existing_archives(project_dir: Path) -> set[str]:
    """Return the ids of already-archived sessions: the FULL id each archive's
    header names, or, for an archive whose header names none (hand-made,
    truncated), the short id its file name ends with.

    The caller tests the full id, then ``session_id[:8]`` — so a session that
    shares a short id with an archived one is still archived, while a legacy
    file without a header keeps deduping as before. Returning file names here
    silently disabled dedup once (a measured failure mode, 2026-08: every
    sweep re-archived every session). Records live in ``perdure/`` only.
    """
    archives_dir = project_dir / "perdure" / "archives"
    ids: set[str] = set()
    if archives_dir.exists():
        for f in archives_dir.glob("session-*.md"):
            full = archive_session_id(f)
            if full:
                ids.add(full)
                continue
            # filename: session-<date>-<slug>-<shortid>.md
            parts = f.stem.rsplit("-", 1)
            if len(parts) == 2 and len(parts[1]) == 8:
                ids.add(parts[1])
    return ids


def sweep_project(project_dir: Path, fmt: str, force: bool) -> list[Path]:
    """Archive every JSONL for this project that isn't already archived."""
    check_archive_dir(project_dir)
    jsonl_dir = projects_dir_for(project_dir)
    if not jsonl_dir.exists():
        raise FileNotFoundError(f"No project dir found: {jsonl_dir}")

    archived = set() if force else existing_archives(project_dir)
    to_archive = []
    for jsonl in sorted(jsonl_dir.glob("*.jsonl")):
        session_id = jsonl.stem
        if session_id in archived or session_id[:8] in archived:
            continue
        to_archive.append(jsonl)

    written: list[Path] = []
    for jsonl in to_archive:
        try:
            path = export_session(jsonl, None, fmt, project_dir)
            written.append(path)
            print(f"  archived: {path.name}")
        except Exception as e:
            print(f"  skipped {jsonl.name}: {e}", file=sys.stderr)
    return written


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export Claude Code session JSONLs to markdown archives.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--session-id", help="UUID of session to archive (a Claude Code session, "
                                             "a Cursor conversation, or a Grok CLI session)")
    parser.add_argument("--transcript", type=Path,
                        help="Archive this transcript file (Claude Code's, Cursor's or Grok CLI's) instead of "
                             "looking it up by --session-id")
    parser.add_argument("--output", type=Path,
                        help="Output file path (default: archives/<auto>.md)")
    parser.add_argument("--format", choices=("brief", "medium", "verbose"),
                        default="medium", help="Output verbosity")
    parser.add_argument("--project-dir", type=Path, default=Path.cwd(),
                        help="Project root (default: cwd)")
    parser.add_argument("--project-id",
                        help="st_dev:st_ino of --project-dir, a real path resolved once by the pre-compact hook: the "
                             "folder is opened at exactly that path and refused unless it is that one")
    parser.add_argument("--alias", type=Path,
                        help="another spelling of --project-dir (the path the hook was given), to tell whether a "
                             "Cursor or Grok chat belongs to the project")
    parser.add_argument("--sweep", action="store_true",
                        help="Archive every JSONL for project that lacks an archive")
    parser.add_argument("--force", action="store_true",
                        help="Re-archive even if archive exists (sweep mode)")
    args = parser.parse_args()

    ident = None
    if args.project_id:
        m = re.fullmatch(r"(\d+):(\d+)", args.project_id)
        if not m or not args.project_dir.is_absolute():
            parser.error("--project-id takes <st_dev>:<st_ino>, with --project-dir an absolute real path")
        project_dir, ident = Path(os.path.abspath(args.project_dir)), (int(m.group(1)), int(m.group(2)))
    aliases = (Path(os.path.abspath(args.alias if args.alias else args.project_dir)),)

    try:
        if ident is None and not args.output and _pa.anchored_writes():
            # a path given by hand: resolved once, step by step, every link and folder on the way checked (the hook
            # checks its own); the real path that check verified is the one used, never a second resolution
            real, bad = _pa.archive_dir_check(args.project_dir)
            if bad:
                raise Refused(bad[1])
            if real is None:
                raise Refused(f"{args.project_dir} does not exist or cannot be resolved safely; not archiving there")
            project_dir = Path(real)
        elif ident is None:                         # --output, or Windows: by path, as before
            project_dir = args.project_dir.resolve()
        if args.sweep:
            written = sweep_project(project_dir, args.format, args.force)
            print(f"\nSweep complete: {len(written)} archive(s) written to "
                  f"{project_dir / 'perdure' / 'archives'}")
            return 0

        if args.transcript:
            jsonl = args.transcript
        elif not args.session_id:
            parser.error("--session-id required (or use --sweep)")
        else:
            jsonl = find_jsonl_for_session(args.session_id, project_dir)
        out = export_session(jsonl, args.output, args.format, project_dir, session_id=args.session_id,
                             aliases=aliases, project_ident=ident)
    except Refused as e:
        print(f"export-session.py: refused: {e}", file=sys.stderr)
        return 1
    print(f"Archive written: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
