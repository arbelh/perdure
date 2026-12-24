#!/usr/bin/env python3
"""SessionStart hook, Codex only: give the session perdure's records rule.

Codex followed perdure only where an instructions file it reads carried the
records rule (ADR-012, item 7), and placing that file was the user's job.
This hook removes the step: when a session starts, clears or compacts, it
prints the rule from templates/AGENTS.user.md, which Codex adds to the
session as developer context. A resumed or forked session already carries it
in its history, so those sources are skipped, here and in the hook's matcher.

Codex only. .codex-plugin/plugin.json lists hooks/codex-session-start.json
beside hooks/hooks.json; Claude Code reads hooks/hooks.json alone, so it never
runs this and keeps its own route (/perdure:install writes the rule into
CLAUDE.md).

Silent when an instructions file Codex reads already carries a
perdure-records begin marker: the global file ($CODEX_HOME, else ~/.codex)
and one file in each directory from the git top down to the working
directory, chosen as Codex 0.155.1 chooses them. Globally Codex reads the
first non-empty of AGENTS.override.md and AGENTS.md. In a project directory
it takes the first of the two that exists, so a blank override there hides
that directory's AGENTS.md and Codex reads neither.

Not mirrored: Codex's project_doc_fallback_filenames and
project_doc_max_bytes settings. A marker only in a fallback-named file, or
past the byte limit, is judged differently here than in Codex.

Off switches are Codex's own: leave the hook untrusted in /hooks, or remove
the plugin. Fail-open: any error prints nothing and exits 0, because a
session must never fail to start over this hook.

Lessons (4.5.0): after the rule, or alone when an instructions file already
carries the rule, it prints the index of the project's lessons
(perdure/lessons/, scripts/_lessons.py), fenced as data and starting with
`[perdure lessons]`. Unlike Claude Code's index it keeps the lessons tied only
to paths, since Codex gets no per-tool delivery in this release. The index is
built under a 1.5 s budget, backed by a timer: when it fails or runs slow, the
rule still prints, alone or with one line saying the index stopped.
`"lessons": false` in ~/.claude/perdure-preferences.json, or PERDURE_LESSONS=
off (0, false) in the environment, turns the index off and leaves the rule.
With `"lessons-log": true` it appends one session-start row to
~/.claude/perdure-lessons-log.jsonl (counts and ids, no lesson text), with
`host` `codex` (PLUGIN_ROOT set, as Codex sets it for this hook).
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

T0 = time.monotonic()
HARD_STOP_S = 2.0                       # the timer behind the index's 1.5 s budget

BEGIN = "<!-- perdure-records:begin -->"
END = "<!-- perdure-records:end -->"
SOURCES = {"startup", "clear", "compact"}


def plugin_root() -> Path:
    for var in ("PLUGIN_ROOT", "CLAUDE_PLUGIN_ROOT"):
        value = os.environ.get(var)
        if value:
            return Path(value)
    return Path(__file__).resolve().parent.parent


def rule_text(root: Path) -> str:
    """The rule between the markers of templates/AGENTS.user.md."""
    text = (root / "templates" / "AGENTS.user.md").read_text(encoding="utf-8")
    start = text.index(BEGIN) + len(BEGIN)
    return text[start:text.index(END, start)].strip()


class _Stop(BaseException):
    """The backstop timer fired while the index was being built."""


def _alarm(seconds):
    """Arm a timer that raises _Stop in the main thread; returns a disarm
    function (a no-op where signals or timers are unavailable)."""
    try:
        import signal
        if not hasattr(signal, "setitimer"):
            return lambda: None

        def fire(signum, frame):
            raise _Stop()
        old = signal.signal(signal.SIGALRM, fire)
        signal.setitimer(signal.ITIMER_REAL, seconds)

        def disarm():
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)
        return disarm
    except Exception:
        return lambda: None


def lessons_index(cwd: Path, event: dict, used: int = 0) -> str:
    """The lessons index for the project above cwd (4.5.0), from
    scripts/_lessons.py, or '' (no perdure/lessons/, lessons off, any error).
    Codex gets the index only: no per-tool delivery in this release, so it
    tells the model to read a lesson's file before relying on it, and keeps
    the lessons tied only to paths. Built under the budget and a timer: past
    them it returns one line saying the index stopped. `used` is the size of
    what precedes it (the rule): the whole output stays within
    _lessons.CONTEXT_CHARS, under Codex's and Claude Code's 10,000-character
    cap on hook context."""
    v = os.environ.get("PERDURE_LESSONS")
    if isinstance(v, str) and v.strip().lower() in ("off", "0", "false"):
        return ""
    mod, root, rows = None, None, []
    disarm = _alarm(max(0.2, HARD_STOP_S - (time.monotonic() - T0)))
    try:
        import importlib.util
        for base in (plugin_root(), Path(__file__).resolve().parent.parent):
            cand = base / "scripts" / "_lessons.py"
            if cand.is_file():
                spec = importlib.util.spec_from_file_location("_lessons", cand)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                break
        else:
            return ""
        if not mod.lessons_enabled():
            return ""
        root = mod.find_root(cwd)
        if root is None:
            return ""
        stats = {}
        text = mod.index_text(root, per_tool=False, budget=mod.Budget(mod.BUDGET_S, start=T0), stats=stats,
                              chars=max(0, mod.CONTEXT_CHARS - used))
        disarm()
        row = _row(mod, event, root)
        row.update(source=event.get("source") if isinstance(event.get("source"), str) else None,
                   shown=stats.get("shown", 0), path_only_omitted=0, withheld=stats.get("withheld", 0),
                   malformed=stats.get("malformed", 0), total=stats.get("total", 0))
        rows.append(row)
        if stats.get("stopped"):
            rows.append(dict(_row(mod, event, root), error="BudgetExceeded", where="index"))
        return text
    except _Stop:
        disarm()
        if mod is not None and root is not None:
            rows.append(dict(_row(mod, event, root), error="HardStop", where="index"))
        return ("[perdure lessons] The lessons index stopped at its time budget; read perdure/lessons/ "
                "directly if a lesson matters to this task.") if root is not None else ""
    except BaseException as e:
        disarm()
        if mod is not None and hasattr(mod, "utc_now"):
            rows.append(dict(_row(mod, event, root), error=type(e).__name__, where="index"))
        return ""
    finally:
        disarm()
        try:
            if rows and mod is not None and mod.log_enabled():
                mod.append_log(rows)
        except BaseException:
            pass


def _row(mod, event: dict, root) -> dict:
    """A log row's common fields. `host` is `codex` when PLUGIN_ROOT is set,
    which Codex sets for this hook (codex-session-start.json runs it as
    ${PLUGIN_ROOT}), so the shadow run tells Codex's rows from Claude Code's,
    which carry no host."""
    row = {"ts": mod.utc_now(), "v": mod.plugin_version(), "event": "session-start",
           "session": mod.log_id(event.get("session_id")), "agent": mod.log_id(event.get("agent_id")),
           "tool_use": None, "repo": str(root) if root is not None else None}
    if os.environ.get("PLUGIN_ROOT"):
        row["host"] = "codex"
    return row


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def global_text(codex_home: Path) -> str:
    """Codex's global file: the first non-empty of the override and AGENTS.md."""
    for name in ("AGENTS.override.md", "AGENTS.md"):
        text = read(codex_home / name)
        if text.strip():
            return text
    return ""


def project_text(directory: Path) -> str:
    """A project directory's file: the first of the two that exists, read as is."""
    for name in ("AGENTS.override.md", "AGENTS.md"):
        path = directory / name
        if path.is_file():
            return read(path)
    return ""


def git_top(start: Path) -> Path | None:
    for directory in (start, *start.parents):
        if (directory / ".git").exists():
            return directory
    return None


def instruction_texts(cwd: Path) -> list:
    codex_home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    top = git_top(cwd)
    if top is None:
        directories = [cwd]
    else:
        parts = cwd.relative_to(top).parts
        directories = [top] + [top.joinpath(*parts[:i + 1]) for i in range(len(parts))]
    return [global_text(codex_home)] + [project_text(d) for d in directories]


def main() -> int:
    try:
        raw = sys.stdin.read()
        try:
            event = json.loads(raw) if raw.strip() else {}
        except ValueError:
            event = {}
        if not isinstance(event, dict):
            event = {}
        source = event.get("source")
        if source is not None and source not in SOURCES:
            return 0
        cwd = Path(event.get("cwd") or os.getcwd()).resolve()
        parts = []
        if not any(BEGIN in text for text in instruction_texts(cwd)):
            try:
                parts.append(rule_text(plugin_root()))
            except Exception:
                pass
        try:
            joined = "\n\n".join(parts)
            used = len(joined.encode("utf-16-le", "surrogatepass")) // 2 + (2 if parts else 0)
            index = lessons_index(cwd, event, used=used)          # UTF-16 units, as the cap counts
        except BaseException:
            index = ""                   # the rule never waits on the index
        if index:
            parts.append(index)
        if parts:
            sys.stdout.write(json.dumps({"hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": "\n\n".join(parts),
            }}))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
