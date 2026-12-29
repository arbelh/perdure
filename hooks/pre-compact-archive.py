#!/usr/bin/env python3
"""PreCompact hook — auto-archive the current session before compaction.

Gated by the user preference `auto-archive-before-compact` in
~/.claude/perdure-preferences.json (default: false).

Design:
- If the preference is false or missing, this hook exits 0 immediately (no-op).
- If the preference is true, this hook identifies the compacting session from the
  hook event JSON on stdin (session_id / transcript_path — authoritative), falling
  back to the most-recently-modified JSONL in ~/.claude/projects/<cwd-slug>/ only
  when the event carries neither (mtime guessing is unreliable when background
  sessions run concurrently), and invokes scripts/export-session.py to write a
  markdown archive.
- The archive lands in the PROJECT ROOT of the event's `cwd` (4.3.0), not in the
  hook process's own folder: the nearest folder at or above cwd holding
  perdure/, never crossing a folder that holds .git; else the repo top; else cwd
  itself. A session working in a subfolder therefore leaves no stray perdure/
  there. When that root would be the home folder and home holds no perdure/,
  nothing is archived and a log line says so. Since 4.5.1 the walk never goes
  above the home folder; outside it, it climbs only into folders this user
  owns and that not every user can write; and a project folder, perdure/ or
  perdure/archives/ every user can write, or another user owns (root
  included), is refused, with a log line naming why. The
  rule, and the transcript-
  folder slug the fallback uses, live in scripts/_paths.py, shared with
  export-session.py and raw-index.py (the hook's own copy of the slug had
  replaced "/" only, so the fallback missed every path holding "_" or ".").
- Failures are logged to stderr but the hook always exits 0 — never block /compact.
- Idempotent with the manual archive skill: the same archive filename scheme is used,
  and re-invocation rewrites the session's existing archive (export-session.py
  keeps one file per session id).

Stdin: Claude Code passes the hook event JSON; used to identify the session and
its working folder (`cwd`; the hook process's own folder only when absent).

Cursor (the agent in Cursor and in the Grok Build desktop app), 4.5.0: a
preCompact payload, known by a non-empty string cursor_version, is archived
under the same preference. The transcript is taken only where Cursor files
this chat for one of the event's workspace folders,
~/.cursor/projects/<folder's slug>/agent-transcripts/<id>/<id>.jsonl (Cursor's
slug and id rules: scripts/_paths.py), so one project never receives another's
chat; transcript_path, when given, must be that file. With no such file (a
Project chat on a Grok Build worker, whose transcript stays in the worker's
own store), or more than one, nothing is archived. The archive goes to that
folder's project (archive_root, as above), named and stamped as Claude
Code's; export-session.py reads Cursor's format. The reply is always empty:
as under Claude Code, the archive is said only in the hooks log (stderr). Up
to three registrations run per event (the plugin copy's cursor/hooks.json,
the user hooks file, the imported Claude Code hooks/hooks.json): a run waits
up to ARCHIVE_WAIT_S for the conversation's archive lock, and skips when the
transcript's path, size and mtime are those it was last archived at (the
mark in <session>.archive.json in lessons-delivery.py's state folder, read
and written under that lock with its helpers). Without a usable state folder
or the lock, nothing is archived. _paths.py and the exporter come from this
hook's own plugin root, never CLAUDE_PLUGIN_ROOT. The export gets
CURSOR_EXPORT_S, so a run stays under the 60 s cursor/hooks.json gives it;
the archive is written through a temporary file and a rename, so a run
stopped mid-write never leaves half of one.

Grok CLI, 4.5.1: its PreCompact payload (GROK_PLUGIN_ROOT set and its own
hookEventName `pre_compact`, lessons-delivery.py's is_grok) is archived under
the same preference. Grok 2.0.25 keeps a session in Cursor's format at
$GROK_HOME/agent-host/projects/<cursor_slug(folder)>/agent-transcripts/<id>/
<id>.jsonl (GROK_HOME defaulting to ~/.grok), the transcript_path the payload
carries (a live probe, 2026-12-28); grok_match takes it only there, by
cursor_match's rules, for the event's cwd or workspaceRoot. The export, the
lock, the mark and the timeout are the Cursor branch's (export_locked).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

PREFS_PATH = Path.home() / ".claude" / "perdure-preferences.json"
PROJECTS_ROOT = Path.home() / ".claude" / "projects"
CURSOR_PROJECTS = Path.home() / ".cursor" / "projects"
PREF_KEY = "auto-archive-before-compact"
ARCHIVE_WAIT_S = 10.0       # Cursor: the wait for another registration archiving the same chat
CURSOR_EXPORT_S = 40        # Cursor: the export's timeout; with the waits, under cursor/hooks.json's 60 s


def log(msg: str) -> None:
    """Write to stderr; hook stdout may be consumed by the host."""
    print(f"[perdure:pre-compact] {msg}", file=sys.stderr)


def preference_enabled() -> bool:
    """Return True only if the preference is explicitly set to true."""
    if not PREFS_PATH.exists():
        return False
    try:
        data = json.loads(PREFS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        # ValueError covers json.JSONDecodeError AND UnicodeDecodeError, as in
        # rot-lint-gate.py's read of the same file; an undecodable file used to
        # reach main()'s catch-all as an "unexpected" error.
        log(f"could not read preferences ({e}); skipping")
        return False
    prefs = (data.get("preferences") or {}) if isinstance(data, dict) else None
    if not isinstance(prefs, dict):
        log("could not read preferences (not an object holding a preferences object); skipping")
        return False
    val = prefs.get(PREF_KEY, False)
    return val is True  # strict: no truthy coercion


def load_paths(own: bool = False):
    """Import scripts/_paths.py (CLAUDE_PLUGIN_ROOT first, then this file's
    plugin root) — the ONE definition of the transcript-folder slug and the
    archive root. None when unlocatable; the caller skips (fail open).
    own=True (Cursor's payload) takes this file's plugin root only, as
    lessons-delivery.py's load_lessons does: a stale CLAUDE_PLUGIN_ROOT naming
    an older Perdure, whose _paths has no cursor_chat_name, failed the archive
    there (Gemini, 2026-12-23)."""
    import importlib.util
    for base in ((Path(__file__).resolve().parent.parent,) if own else
                 (os.environ.get("CLAUDE_PLUGIN_ROOT"), Path(__file__).resolve().parent.parent)):
        if not base:
            continue
        cand = Path(base) / "scripts" / "_paths.py"
        if cand.exists():
            spec = importlib.util.spec_from_file_location("_paths", cand)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    return None


def archive_root_why(pa, cwd: Path, what: str):
    """(root, "") for the session's archive, or (None, the log line): _paths.py's
    archive_root_why, which never walks above the home folder, outside it
    climbs only into folders this user owns and that not every user can
    write, and refuses a folder, perdure/ or perdure/archives/ every user can
    write or another user owns, root included (4.5.1). The line
    names the reason and advice that fits it; `what` is "session" or "chat".
    A CLAUDE_PLUGIN_ROOT naming an older build whose _paths lacks it gets that
    build's archive_root and its one reason."""
    fn = getattr(pa, "archive_root_why", None)
    if fn is not None:
        root, kind, why = fn(cwd)
    else:
        root, kind, why = pa.archive_root(cwd), "home", (
            f"the project root for {cwd} would be the home folder, which holds no perdure/; not archiving there")
    if root is not None:
        return root, ""
    advice = {
        "home": f"open the {what} in a project folder",
        "world-writable": f"every user can write to that folder, so another could plant or read the archive; "
                          f"open the {what} in a folder of your own",
    }.get(kind)
    return None, (f"{why} ({advice})" if advice else why)


def project_slug(cwd: Path) -> str:
    """Claude Code's transcript-folder name for a working folder: the scripts'
    rule (every character outside [A-Za-z0-9] becomes "-"), from _paths.py."""
    pa = load_paths()
    if pa is None:
        raise RuntimeError("scripts/_paths.py not found")
    return pa.project_slug(cwd)


def find_current_session_jsonl(cwd: Path) -> Path | None:
    """Return the most-recently-modified JSONL for this cwd, or None."""
    project_dir = PROJECTS_ROOT / project_slug(cwd)
    if not project_dir.is_dir():
        return None
    jsonls = sorted(
        project_dir.glob("*.jsonl"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return jsonls[0] if jsonls else None


def claude_transcript(session_id: str, cwd: Path) -> Path | None:
    """The session's transcript in Claude Code's store, or None.

    Looked up where export-session.py looks: <slug of cwd>/<id>.jsonl, then
    any project folder. Codex runs this hook too (its plugin manifest lists
    hooks/hooks.json, and its PreCompact event carries its own session id and
    a transcript in ~/.codex/sessions/), and Claude Code's store has nothing
    for it: before 4.5.0 the export then failed and the hook logged the
    export's traceback at every Codex compaction (R5 check, 2026-12-17)."""
    if not session_id or "/" in session_id or session_id in (".", ".."):
        return None
    try:
        pa = load_paths()
        if pa is not None:
            cand = PROJECTS_ROOT / pa.project_slug(cwd) / f"{session_id}.jsonl"
            if cand.is_file():
                return cand
        if any(c in session_id for c in "*?[]"):
            return None
        return next((p for p in PROJECTS_ROOT.glob(f"*/{session_id}.jsonl") if p.is_file()), None)
    except OSError:
        return None


def locate_export_script(own: bool = False) -> Path | None:
    """Find scripts/export-session.py relative to this hook's plugin root
    (own=True: that root only, as load_paths)."""
    # ${CLAUDE_PLUGIN_ROOT} when invoked by Claude Code; fallback to __file__ parent
    plugin_root = None if own else os.environ.get("CLAUDE_PLUGIN_ROOT")
    if plugin_root:
        candidate = Path(plugin_root) / "scripts" / "export-session.py"
        if candidate.exists():
            return candidate
    # Fallback: walk up from this file's location
    here = Path(__file__).resolve()
    candidate = here.parent.parent / "scripts" / "export-session.py"
    if candidate.exists():
        return candidate
    return None


def read_event() -> dict:
    """The hook event JSON from stdin, or {} when absent or unparseable."""
    try:
        if sys.stdin.isatty():
            return {}
        raw = sys.stdin.read()
        if not raw.strip():
            return {}
        event = json.loads(raw)
    except Exception:
        return {}
    return event if isinstance(event, dict) else {}


def event_cwd(event: dict) -> Path:
    """The session's working folder from the event; this process's own folder
    only when the event carries no usable absolute one."""
    cwd = event.get("cwd")
    if isinstance(cwd, str) and cwd.strip() and os.path.isabs(cwd):
        p = Path(os.path.normpath(cwd))
        if p.is_dir():
            return p
    return Path.cwd()


def session_from_event(event: dict) -> str | None:
    """Return the compacting session's id from the hook event."""
    sid = event.get("session_id")
    if isinstance(sid, str) and sid.strip():
        return sid.strip()
    tp = event.get("transcript_path")
    if isinstance(tp, str) and tp.endswith(".jsonl"):
        return Path(tp).stem
    return None


def load_delivery():
    """hooks/lessons-delivery.py beside this file, for Cursor's shared state
    (its state folder, lock and file helpers); None when it is missing."""
    import importlib.util
    cand = Path(__file__).resolve().parent / "lessons-delivery.py"
    if not cand.is_file():
        return None
    spec = importlib.util.spec_from_file_location("_perdure_lessons_delivery", cand)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def project_args(root) -> list | None:
    """export-session.py's arguments for the archive root, resolved once here,
    after archive_root_why checked its path as given: --project-dir the real
    path, --project-id its st_dev:st_ino, --alias the path as given (to tell
    whether a Cursor or Grok chat belongs to it). The exporter opens exactly
    that path and refuses another folder there, so a link swapped between
    this process and that one cannot move the archive (Gemini's review of
    9b4d9ce). The real path is _paths.archive_dir_check's, the one its
    resolver verified; None when that refuses, finds nothing, or the folder
    cannot be read."""
    check = getattr(load_paths(own=True), "archive_dir_check", None)
    try:
        real, bad = check(root) if check is not None else (os.path.realpath(str(root)), None)
        if bad or real is None:
            return None                      # refused or unresolved now: never archived by a path not checked
        st = os.stat(real)
    except (OSError, ValueError, AttributeError):
        return None
    return ["--project-dir", real, "--project-id", f"{st.st_dev}:{st.st_ino}", "--alias", str(root)]


def plain_file_in(store: Path, parts) -> str | None:
    """The real path of store/<parts...> when it is a readable regular file
    with no link anywhere from the store down to it (an lstat of the store and
    of each part) and its real path is exactly that path under the store's
    real path; else None. Cursor's and Grok CLI's stores alike. The walk
    starts at the store: a link above it, such as ~/.grok or ~/.cursor being
    a link, is the user's own home layout and is accepted (Codex's
    pre-release review noted it; kept). An empty part is refused: Cursor's
    folder name for "/" is empty, and the store's own agent-transcripts/
    must not stand in for a workspace's (Gemini's review of 9b4d9ce)."""
    import stat
    if not all(parts):
        return None
    try:
        cur = store
        for part in (None,) + tuple(parts):           # the store itself, then each part below it
            cur = cur / part if part else cur
            st = os.lstat(cur)
            if stat.S_ISLNK(st.st_mode) or (part == parts[-1] and not stat.S_ISREG(st.st_mode)):
                return None
        real = os.path.realpath(cur)
        if real == os.path.join(os.path.realpath(store), *parts) and os.access(real, os.R_OK):
            return real
    except (OSError, ValueError):
        pass
    return None


def cursor_match(event: dict, pa):
    """(workspace root, transcript) for the compacting chat, or (None, why).
    The transcript is taken only where Cursor files this chat for one of the
    event's workspace folders: ~/.cursor/projects/<cursor_slug(folder)>/
    agent-transcripts/<name>/<name>.jsonl, <name> the conversation id as
    Cursor writes it (both rules in scripts/_paths.py): a readable regular
    file with no link anywhere from ~/.cursor/projects down to it (an lstat
    of each part), whose real path is exactly that path under the store's
    real path, so a link inside the store to another project's folder or
    file never counts. A folder is tried as given and resolved. Nothing
    unless exactly one transcript matches, for exactly one folder, and
    transcript_path, when the event carries one, is that file."""
    name = pa.cursor_chat_name(event.get("conversation_id"))
    if name is None:
        return None, "the event names no conversation; nothing to archive"
    wr = event.get("workspace_roots")
    roots = [r for r in wr[:32] if isinstance(r, str) and os.path.isabs(r) and len(r) <= 4096
             and os.path.isdir(r)] if isinstance(wr, list) else []
    if not roots:
        return None, "the event names no workspace folder; not archiving"
    found = {}
    for r in roots:
        for form in dict.fromkeys((r, os.path.realpath(r))):
            real = plain_file_in(CURSOR_PROJECTS, (pa.cursor_slug(form), "agent-transcripts", name, f"{name}.jsonl"))
            if real:
                found.setdefault(real, set()).add(r)
    if not found:
        return None, ("no local transcript for this chat in its workspace's Cursor folder (a Project chat "
                      "on a Grok Build worker keeps its own); nothing to archive")
    if len(found) > 1 or len(next(iter(found.values()))) > 1:
        return None, "more than one workspace folder matches this chat's transcript; nothing archived"
    real, owners = next(iter(found.items()))
    tp = event.get("transcript_path")
    if isinstance(tp, str) and tp.strip():
        try:
            same = os.path.realpath(tp) == real
        except (OSError, ValueError):
            same = False
        if not same:
            return None, "transcript_path is not this workspace's transcript of this chat; nothing archived"
    return (next(iter(owners)), Path(real)), ""


def cursor_archive(event: dict, LD) -> int:
    """Archive a Cursor chat before it compacts (see the docstring). Always 0
    and never a reply: what happened goes to stderr."""
    pa = load_paths(own=True)
    if pa is None:
        log("could not locate scripts/_paths.py; skipping")
        return 0
    match, why = cursor_match(event, pa)
    if match is None:
        log(why)
        return 0
    ws, tx = match
    sid = pa.cursor_chat_name(event.get("conversation_id"))      # no path separator: it names the archive
    return export_locked(LD, pa, LD.state_key(LD.from_cursor(event)), ws, tx, sid, "chat")


def export_locked(LD, pa, key: str, ws, tx: Path, sid, what: str) -> int:
    """Archive transcript tx of the compacting chat or session (what) into
    ws's archive root, once per state of the transcript: under the archive
    lock of its state key, with the mark of the transcript's path, size and
    mtime it was last archived at. Cursor's and Grok CLI's alike. Always 0."""
    import hashlib
    cwd = Path(os.path.normpath(ws))
    root, why = archive_root_why(pa, cwd, what)
    if root is None:
        log(why)
        return 0
    script = locate_export_script(own=True)
    if script is None or not key:
        log(f"could not locate scripts/export-session.py, or the event names no {what}; skipping")
        return 0
    dfd, why = LD.open_state_dir(create=True)
    if dfd is None:
        log(f"not archiving: {why}")
        return 0
    lock = None
    try:
        lock = LD.hold_lock_within(dfd, f"{key}.archive", ARCHIVE_WAIT_S)
        if lock is None:
            log(f"another run is archiving this {what}; skipping")
            return 0
        st = tx.stat()
        mark = [hashlib.sha256(str(tx).encode("utf-8", "replace")).hexdigest(), st.st_size, st.st_mtime_ns]
        name = f"{key}.archive.json"       # the mark: read and written under the archive lock only
        if LD.read_doc(dfd, name).get("archived") == mark:
            log(f"this {what}'s transcript is archived as it stands; nothing to do")
            return 0
        where = project_args(root)
        if where is None:
            log(f"{root} cannot be read; not archiving there")
            return 0
        cmd = [sys.executable, str(script), f"--session-id={sid}", "--transcript", str(tx),   # an id may start with "-"
               *where, "--format", "medium"]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=CURSOR_EXPORT_S, check=False)
        except subprocess.TimeoutExpired:
            log(f"archive timed out after {CURSOR_EXPORT_S}s; skipping")
            return 0
        if result.returncode != 0:
            last = next((l for l in reversed(result.stderr.strip().splitlines()) if l.strip()), "")
            log(f"archive exit {result.returncode}: {last[:200]}")
            return 0
        log(f"archived before compacting: {result.stdout.strip() or '(no output)'}")
        LD.write_state(dfd, name, set(), extra={"archived": mark})
    finally:
        if lock is not None:
            os.close(lock)
        os.close(dfd)
    return 0


def grok_store() -> Path:
    """Grok CLI's transcript store: $GROK_HOME/agent-host/projects, GROK_HOME
    defaulting to ~/.grok (Grok's docs, 17-sessions.md)."""
    gh = os.environ.get("GROK_HOME", "")
    return (Path(gh) if os.path.isabs(gh) else Path.home() / ".grok") / "agent-host" / "projects"


def grok_match(event: dict, pa):
    """(working folder, transcript) for the compacting Grok CLI session, or
    (None, why). Grok 2.0.25 keeps a session in Cursor's format at
    <grok_store()>/<cursor_slug(folder)>/agent-transcripts/<id>/<id>.jsonl,
    the transcript_path its PreCompact payload carries (a live probe,
    2026-12-28). Taken only there, by cursor_match's rules: the session's id
    as the name, the event's cwd and workspaceRoot each as given and
    resolved, plain_file_in, exactly one transcript, and transcript_path,
    when the event carries one, that file. The folders that claim it count by
    real path, so two spellings of one folder are one; two folders are
    refused (Grok's folder names fold "/" and "-" alike, so /x/a-b and /x/a/b
    share one: a sibling project must never receive the archive), and never
    picked by order (a security review, 2026-12-28). The archive folder is
    workspaceRoot as Grok spells it when it is that folder, else cwd, else
    its real path: the archive root's walk reads the spelling's parents."""
    name = pa.cursor_chat_name(event.get("session_id"))
    if name is None:
        return None, "the event names no session; nothing to archive"
    roots = list(dict.fromkeys(r for r in (event.get("cwd"), event.get("workspaceRoot"))
                               if isinstance(r, str) and os.path.isabs(r) and len(r) <= 4096 and os.path.isdir(r)))
    if not roots:
        return None, "the event names no working folder; not archiving"
    found = {}
    for r in roots:
        for form in dict.fromkeys((r, os.path.realpath(r))):
            real = plain_file_in(grok_store(), (pa.cursor_slug(form), "agent-transcripts", name, f"{name}.jsonl"))
            if real:
                found.setdefault(real, set()).add(os.path.realpath(r))
    if not found:
        return None, "no transcript for this session in Grok's store for its folder; nothing to archive"
    if len(found) > 1:
        return None, "more than one transcript in Grok's store matches this session; nothing archived"
    real, owners = next(iter(found.items()))
    if len(owners) > 1:
        return None, "more than one folder claims this session's transcript in Grok's store; nothing archived"
    tp = event.get("transcript_path")
    if isinstance(tp, str) and tp.strip():
        try:
            same = os.path.realpath(tp) == real
        except (OSError, ValueError):
            same = False
        if not same:
            return None, "transcript_path is not this session's transcript in Grok's store; nothing archived"
    owner = next(iter(owners))
    ws = next((r for r in (event.get("workspaceRoot"), event.get("cwd")) if r in roots and os.path.realpath(r) == owner), owner)
    return (ws, Path(real)), ""


def grok_archive(event: dict, LD) -> int:
    """Archive a Grok CLI session before it compacts (4.5.1): grok_match, then
    export_locked, as Cursor's. Always 0 and never a reply."""
    pa = load_paths(own=True)
    if pa is None:
        log("could not locate scripts/_paths.py; skipping")
        return 0
    event = LD.from_grok(event)
    match, why = grok_match(event, pa)
    if match is None:
        log(why)
        return 0
    ws, tx = match
    return export_locked(LD, pa, LD.state_key(event), ws, tx, pa.cursor_chat_name(event.get("session_id")), "session")

def _run() -> int:
    # The event JSON on stdin identifies WHICH session is compacting —
    # authoritative when present (mtime guessing misfires with concurrent
    # background sessions).
    event = read_event()
    session_id = session_from_event(event)

    if not preference_enabled():
        # Silent no-op — the common case when preference is false/missing
        return 0

    if "cursor_version" in event:       # no other host sends it
        LD = load_delivery()
        if LD is not None and LD.is_cursor(event):
            return cursor_archive(event, LD) if event.get("hook_event_name") == "preCompact" else 0

    if os.environ.get("GROK_PLUGIN_ROOT") and isinstance(event.get("hookEventName"), str):   # Grok CLI's plugin hook
        LD = load_delivery()
        if LD is not None and LD.is_grok(event):
            return grok_archive(event, LD) if event.get("hookEventName") == "pre_compact" else 0

    pa = load_paths()
    if pa is None:
        log("could not locate scripts/_paths.py; skipping")
        return 0
    cwd = event_cwd(event)
    root, why = archive_root_why(pa, cwd, "session")
    if root is None:
        log(why)
        return 0
    if session_id is None:
        jsonl = find_current_session_jsonl(cwd)
        if jsonl is None:
            log(f"no JSONL found for cwd {cwd}; skipping")
            return 0
        session_id = jsonl.stem  # filename without .jsonl
        log("event JSON carried no session id; fell back to newest JSONL by mtime")

    if claude_transcript(session_id, cwd) is None:
        log(f"no Claude Code transcript for session {session_id[:40]}; nothing to "
            "archive (a Codex session keeps its own)")
        return 0

    script = locate_export_script()
    if script is None:
        log("could not locate scripts/export-session.py; skipping")
        return 0

    where = project_args(root)
    if where is None:
        log(f"{root} cannot be read; not archiving there")
        return 0
    cmd = [
        sys.executable,
        str(script),
        "--session-id", session_id,
        *where,
        "--format", "medium",
    ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if result.returncode == 0:
            # Extract archive path from script output for user feedback
            output = result.stdout.strip() or "(no output)"
            log(f"archived before /compact: {output}")
        else:
            # the last line of a traceback says what failed; the rest is noise
            last = next((l for l in reversed(result.stderr.strip().splitlines()) if l.strip()), "")
            log(f"archive exit {result.returncode}: {last[:200]}")
    except subprocess.TimeoutExpired:
        log("archive timed out after 60s; skipping")
    except Exception as e:
        log(f"archive raised {type(e).__name__}: {e}")

    # ALWAYS exit 0 — archival failure must never block /compact
    return 0


def main() -> int:
    # The exit-0 guarantee lives HERE: no input, preference file, module or
    # export failure may surface as a hook error that blocks /compact.
    try:
        return _run()
    except Exception as e:
        log(f"unexpected {type(e).__name__}: {e}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
