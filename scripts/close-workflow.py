#!/usr/bin/env python3
"""close-workflow.py — deterministic, zero-turn close for a workflow record.

Why this exists: in headless mode (`claude -p`) skill bodies do not load, so a
model closing a record compensates from convention memory — and measured
compensation drift includes out-of-vocabulary statuses ("closed") that silently
escape the close-gate hook, malformed verdict blocks, and hand-written HANDOFF
pages. This script is the close-side mirror of new-workflow.py: the mechanical
parts of a close, done deterministically, so autonomous flows never improvise
them.

What it does, in order (each step gates the next):
  1. resolves the record: a path to a record in a perdure/workflows folder
     (or its <YYYY>/ folders), or a slug matched exactly against the file's
     stem or the stem without its YYYY-MM-DD- prefix, the top level first,
     then the <YYYY>/ folders. No match, or two, is refused with the
     candidates named; a part of a name never closes a record (4.5.0)
  2. refuses if the frontmatter has no conforming `status:` and says which
     keys to add; an ALREADY-TERMINAL record is verified instead (lint, a
     verdict or skip in `# Review`, page created or refreshed only when it
     passes) and left byte-identical
     unless --skip-review adds the recorded skip it lacked, so a record closed
     by hand can be completed after the fact (4.1.0)
  3. refuses an unclosed code fence or HTML comment (exit 3) before reading
     anything else; then refuses (exit 4) unless `# Review` STATES a verdict
     or a recorded skip, and, on a reopened record, a new one below its
     `(pre-reopen …)` line (scripts/_review.py holds the one reading the lint
     shares, 4.5.0). It judges the text it would write, and writes nothing
     when any check refuses. The gate checks the record, not the
     producer. --skip-review "<reason>" writes the convention's recorded skip
     and proceeds (4.1.0); without it, --abandon "<why>" writes the abandon
     reason as that skip, so a dropped plan closes on one reason (4.3.0)
  4. runs the rot lint; refuses on findings unless --force-lint
  5. sets `status: completed` (or `abandoned` with --abandon), bumps
     `updated:`, and appends --outcome text under `# Outcome` when given
  6. regenerates perdure/HANDOFF.md via the sibling handoff.py, creating it
     at the first close when the project has none (never hand-write that
     page; opt out with preferences.handoff-regen-at-close = false)
  7. lists, one line each, the lessons in perdure/lessons/ whose `source` is
     this record (4.5.0); nothing when there are none

Exit codes: 0 closed or verified · 1 resolution, no frontmatter status, or a
record that is read-only or cannot be written · 2 usage (argparse); an empty
--abandon/--skip-review reason; a --skip-review, --abandon or --outcome text
holding a line break, a control character or a byte that is not UTF-8; a
--skip-review reason the gate would not read as one (conditional, or only a
placeholder or pending words); a record that is not valid UTF-8 · 3 lint
findings (--force-lint overrides; record why; on an already-terminal record an
empty `# Review` is such a finding), an unreadable record (an unclosed fence or
comment, or past the reading limits; --force-lint cannot carry it), or an
--outcome that would leave one · 4 review gate refused (`# Review` states no
verdict in an explicit form, pending, or owing a verdict after a reopen;
absent on a terminal record). A refusal writes nothing, the HANDOFF page
included.

A record passed as a path must sit in a perdure/workflows folder or one of
its <YYYY>/ folders (since 4.5.0; before, any file could be closed). Slug
resolution searches <root>/perdure/workflows/ and its <YYYY>/ folders only.

Usage:
  close-workflow.py <record.md | slug> [--abandon "<reason>"] [--skip-review "<reason>"]
                    [--outcome "<text>"] [--force-lint] [--root DIR]
"""
from __future__ import annotations

import argparse
import unicodedata
import json
import os
import datetime
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

_sv_spec = importlib.util.spec_from_file_location(
    "_status_vocab", Path(__file__).resolve().parent / "_status_vocab.py")
sv = importlib.util.module_from_spec(_sv_spec)
_sv_spec.loader.exec_module(sv)
# the one reading of `# Review`, shared with rot-lint.py (4.5.0)
_rv_spec = importlib.util.spec_from_file_location(
    "_review", Path(__file__).resolve().parent / "_review.py")
rv = importlib.util.module_from_spec(_rv_spec)
_rv_spec.loader.exec_module(rv)


def load_lint(scripts_dir: Path):
    spec = importlib.util.spec_from_file_location("rot_lint", scripts_dir / "rot-lint.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.lint


def _year_dirs(wf: Path) -> list:
    """The real <YYYY>/ folders of a workflows folder (a symlinked one is not read)."""
    return [d for d in sorted(wf.glob("[0-9][0-9][0-9][0-9]")) if d.is_dir() and not d.is_symlink()]


def _under_records(p: Path, root: Path) -> str:
    """'' when p is a regular file, not a symlink, whose resolved path is a
    .md record directly in <root>/perdure/workflows/ or in one of its real
    <YYYY>/ folders; else why not. A symlinked record wrote through to a file
    outside the records, and a relative path closed a record outside --root
    (outside-model cases, 2026-12-17)."""
    wf = Path(os.path.realpath(str(root / "perdure" / "workflows")))
    if os.path.islink(str(p)):
        return "it is a symlink"
    if not p.is_file() or p.suffix != ".md" or p.name == "INDEX.md":
        return "it is not a record file"
    rp = Path(os.path.realpath(str(p)))
    if rp.parent == wf or (rp.parent.parent == wf and re.fullmatch(r"\d{4}", rp.parent.name)):
        return ""
    return f"it is not under {wf} (pass --root <its project root>)"


def resolve(target: str, root: Path) -> Path | None:
    """A path to a record, or a slug looked up by exact name.

    A path (it holds a `/`), relative paths taken from the current folder,
    must lead to a regular record file under <root>/perdure/workflows/ or one
    of its <YYYY>/ folders; anything else is refused, so the closer never
    writes outside the records (outside-model cases 2026-12-17: a file
    `./auth` beside the project took a `status: completed`, a symlinked record
    wrote through to a file outside, a relative path closed a record outside
    --root). A bare name is a slug or a dated name, `.md` optional, matched
    EXACTLY: before 4.5.0 a part of a name was enough, so `auth` closed
    `auth-tokens`. The top level is searched first, the <YYYY>/ folders only
    when it has no match; with no match the records whose names contain the
    target are listed, and nothing is closed."""
    wf = root / "perdure" / "workflows"
    if "/" in target or os.sep in target:
        p = Path(os.path.abspath(target))
        why = _under_records(p, root)
        if not why:
            return p
        print(f"refusing: '{target}' is not a record this close can take: {why}",
              file=sys.stderr)
        return None
    name = target[:-3] if target.endswith(".md") else target
    tiers = [sorted(wf.glob("*.md")), [f for d in _year_dirs(wf) for f in sorted(d.glob("*.md"))]]
    hits = []
    for tier in tiers:
        cands = [h for h in tier if h.name != "INDEX.md" and (h.is_file() or h.is_symlink())]
        hits = [h for h in cands
                if h.stem == name or re.sub(r"^\d{4}-\d{2}-\d{2}-", "", h.stem) == name]
        if hits:
            break
    if len(hits) == 1:
        why = _under_records(hits[0], root)
        if not why:
            return hits[0]
        print(f"refusing: {hits[0].relative_to(wf)} is not a record this close can take: {why}",
              file=sys.stderr)
        return None
    if hits:
        shown = ", ".join(str(h.relative_to(wf)) for h in hits)
        print(f"cannot resolve '{target}': {len(hits)} records have that name — {shown}; "
              f"pass the record's path", file=sys.stderr)
        return None
    near = [h for tier in tiers for h in tier if h.name != "INDEX.md" and h.is_file() and name in h.stem]
    print(f"cannot resolve '{target}': no record is named that"
          + (f"; records whose names contain it: {', '.join(str(h.relative_to(wf)) for h in near)}"
             f" — pass the exact slug or the record's path" if near else ""), file=sys.stderr)
    return None


def heading_index(lines: list[str], heading: str) -> int | None:
    """0-based index of the record's `<heading>` section heading: the first
    heading named exactly that (punctuation after it allowed) at one of the
    record's section levels, outside the frontmatter, fences and comments,
    read with the review gate's scanner; else None. Used for `# Outcome`."""
    s = rv.scan(lines)
    levels = rv.section_levels(lines, s)
    pat = re.compile(rf"^{re.escape(heading)}\W*$", re.I)
    hits = [(n, h[0]) for n in range(1, len(lines) + 1) if s.text_line(n)
            for h in [rv.heading(s.vis[n])] if h and h[0] <= 3 and pat.match(rv.norm(h[1]))]
    at_level = [n for n, lvl in hits if lvl in levels]
    first = at_level or [n for n, _ in hits]
    return first[0] - 1 if first else None


def heading_level_at(lines: list[str], idx: int) -> int:
    """The level of the heading at 0-based index idx, read as the scanner reads
    it: a heading after an HTML comment on its line (`<!-- x --># Outcome`)
    crashed the closer when read raw (code review, 2026-12-17)."""
    s = rv.scan(lines)
    h = rv.heading(s.vis[idx + 1]) if s.text_line(idx + 1) else None
    return h[0] if h else 1


def write_atomically(path: Path, text: str) -> None:
    """Write the record through a fresh temp file beside it, then rename it
    over the record, keeping its mode. A hard-linked record's other name
    keeps its old content, and a reader never sees half a record
    (outside-model case, 2026-12-17: an in-place write changed both names)."""
    import stat
    import tempfile
    try:
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    except OSError:
        # no temp file in a read-only folder: write in place, as before 4.5.0,
        # when the record itself is writable (fifth code review)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return
    try:
        try:
            st = os.lstat(path)
            mode = stat.S_IMODE(st.st_mode) if stat.S_ISREG(st.st_mode) else None
        except OSError:
            mode = None
        if mode is None:
            umask = os.umask(0)
            os.umask(umask)
            mode = 0o666 & ~umask
        if hasattr(os, "fchmod"):
            os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            fd = None
            f.write(text)
        os.replace(tmp, str(path))
    finally:
        if fd is not None:
            os.close(fd)
        if os.path.exists(tmp):
            os.unlink(tmp)


PREFS_PATH = Path.home() / ".claude" / "perdure-preferences.json"


def handoff_regen_enabled() -> bool:
    """Same rule as the close-gate hook: enabled unless the preference is
    explicitly false; an unreadable or wrong-typed prefs file never disables."""
    if not PREFS_PATH.exists():
        return True
    try:
        data = json.loads(PREFS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    prefs = data.get("preferences") if isinstance(data, dict) else None
    if not isinstance(prefs, dict):
        return True
    return prefs.get("handoff-regen-at-close", True) is not False


def heading_level(lines: list[str]) -> str:
    """The record's own section-heading level ("#", "##" or "###"): the
    shallowest level its standard section headings use (Goal, Plan, …
    Outcome); without them its first heading's; H1 when it has none. An H1
    title above H2 sections gave a `# Review` the gate never read, and every
    rerun stacked another (code review, 2026-12-17)."""
    levels = rv.section_levels(lines)
    if levels:
        return "#" * min(levels)
    for l in lines:
        m = re.match(r"^(#{1,3})\s+\S", l)
        if m:
            return m.group(1)
    return "#"


def insert_section(lines: list[str], heading: str, body: list[str]) -> list[str]:
    """Create `<level> <heading>` with `body` before the Outcome section, or at EOF, with a blank line before it."""
    out_ln = heading_index(lines, "Outcome") if heading != "Outcome" else None
    at = out_ln if out_ln is not None else len(lines)
    pad = [""] if at > 0 and lines[at - 1].strip() else []
    return lines[:at] + pad + [f"{heading_level(lines)} {heading}", ""] + body + [""] + lines[at:]


def insert_skip(lines: list[str], skip_line: str) -> list[str]:
    """Put the recorded skip at the END of the review section, below any
    `(pre-reopen …)` line, so the gate reads it; create the section when absent."""
    at = rv.end_line(lines)
    if at is not None:
        tail = [""] if at < len(lines) and lines[at].strip() else []
        return lines[:at] + ["", skip_line] + tail + lines[at:]
    return insert_section(lines, "Review", [skip_line])


ADD = ("add a line `Verdict: <your verdict>`, or `Review: skipped — <reason>`, or rerun with "
       "--skip-review \"<reason>\"")


def gate_refusal(state: str, at, lines: list[str]) -> str:
    """The review gate's refusal, worded for what it found, ending in the one
    line to add (batch 6: the gate reads text, not intent, so the refusal says
    exactly what it would read)."""
    miss = rv.near_miss(lines)
    hint = (f"; line {miss[0]} mentions a verdict but was not read as one: {miss[1]}"
            if miss else "")
    if state == "pending":
        line = lines[at - 1].strip()[:120]
        if miss and miss[0] == at:
            return (f"`# Review` states no verdict; line {at} ({line}) mentions one but was not "
                    f"read as one: {miss[1]} — {ADD}")
        return (f"`# Review` states no verdict and holds a pending marker (line {at}: {line}){hint} — "
                f"{ADD}")
    if state == "reopened":
        return (f"a reopened record owes a new verdict or a recorded skip below the (pre-reopen) "
                f"line (line {at}){hint} — {ADD.replace('add a line', 'add, below it, a line', 1)}")
    return f"`# Review` states no verdict and no recorded skip{hint} — {ADD}"


def refresh_page(root: Path, scripts_dir: Path) -> str:
    """Create the HANDOFF page at the first close, regenerate it after; honour the preference.

    Measured 2026-09-15: headless, the skill's "offer to generate it" has nobody to
    ask, so a fresh project never got the page. Never hand-write it; the hook keeps
    its never-creates rail. Opt-out: handoff-regen-at-close.
    """
    page = root / "perdure" / "HANDOFF.md"
    if not handoff_regen_enabled():
        return "HANDOFF untouched (handoff-regen-at-close is off)"
    verb = "regenerated" if page.exists() else "created"
    try:
        r = subprocess.run([sys.executable, str(scripts_dir / "handoff.py"), str(root)],
                           capture_output=True, text=True, timeout=120)
        return (f"HANDOFF {verb}" if r.returncode == 0
                else f"HANDOFF regeneration FAILED: {r.stderr.strip()[:160]}")
    except Exception as e:  # report, never traceback
        return f"HANDOFF regeneration FAILED: {type(e).__name__}"


def record_lessons(record: Path, root: Path) -> list:
    """One line per lesson whose `source` is this record (4.5.0): the lessons
    the close's capture step wrote, so the close summary can name them and how
    to drop one (delete its file). Never fails a close: any error lists none."""
    try:
        spec = importlib.util.spec_from_file_location(
            "_lessons", Path(__file__).resolve().parent / "_lessons.py")
        les_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(les_mod)
        proj = les_mod.pa.records_root_of(record) or root
        stem = record.stem
        names = {stem, stem[11:]} if re.match(r"\d{4}-\d{2}-\d{2}-", stem) else {stem}
        out = []
        for les in les_mod.iter_lessons(proj):
            if les.ok and les.get("source") in names:
                claim = les_mod.printable(les_mod.one_line(les.get("claim")), None)
                out.append(f"lesson: {les_mod.rel(proj, les.path)} — "
                           f"{claim[:117] + '…' if len(claim) > 120 else claim}")
        return out
    except Exception:
        return []


def text_arg_problem(value) -> str:
    """Why a --skip-review, --abandon or --outcome text cannot go into the
    record as one line, else ''."""
    if value is None:
        return ""
    if any(c in value for c in "\n\r\x0b\x0c\x85\u2028\u2029"):
        return "holds a line break"
    if any(unicodedata.category(c) == "Cc" and c != "\t" for c in value):
        return "holds a control character"
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return "holds a byte that is not UTF-8"
    return ""


def write_or_report(record: Path, text: str) -> bool:
    """Write the record; on an OS error say so and return False, never raise."""
    try:
        write_atomically(record, text)
        return True
    except OSError as e:
        print(f"refusing: could not write {record.name} ({e.strerror or e}); nothing was "
              f"written.", file=sys.stderr)
        return False


def main() -> int:
    # This tool prints non-ASCII markers. stdout/stderr default to the LOCALE
    # encoding, so on a non-UTF-8 machine printing a finding could raise
    # UnicodeEncodeError mid-close (review 2026-08-31).
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("--abandon", metavar="REASON")
    ap.add_argument("--skip-review", metavar="REASON",
                    help="record the convention's conscious skip in # Review when it is empty, then close")
    ap.add_argument("--outcome", metavar="TEXT")
    ap.add_argument("--force-lint", action="store_true")
    ap.add_argument("--root", default=".")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    scripts_dir = Path(__file__).resolve().parent

    # The text arguments go into the record as one line each: a line break
    # could open a fence or a comment that hides `# Outcome` (a TypeError, or
    # an unclosed fence written), and a byte that is not UTF-8 could not be
    # written at all (fifth code review). Refused before anything is read.
    for name, value in (("--skip-review", args.skip_review), ("--abandon", args.abandon),
                        ("--outcome", args.outcome)):
        bad_arg = text_arg_problem(value)
        if bad_arg:
            print(f"refusing: the {name} text {bad_arg}; give it on one line, as plain text. "
                  f"Nothing was written.", file=sys.stderr)
            return 2
    if args.abandon and args.abandon.strip() and rv.empty_reason(args.abandon):
        print("refusing: the --abandon reason is only a placeholder or pending words (an unset "
              "variable leaves `${REASON}`); give the reason the plan was dropped. Nothing was "
              "written.", file=sys.stderr)
        return 2
    if args.skip_review and args.skip_review.strip():
        why = []
        probe = (f"Review: skipped — {args.skip_review.strip()} "
                 f"({datetime.date.today().isoformat()}; recorded by close-workflow.py --skip-review)")
        if not rv.text_signal(probe, probe, why):
            if why and "conditional" in why[0]:
                print("refusing: --skip-review's reason is conditional: a skip reason says why the "
                      "review is skipped, not when it will happen; record the review later or give "
                      "the reason. Nothing was written.", file=sys.stderr)
            else:
                print(f"refusing: --skip-review's reason would not be read as a skip "
                      f"({why[0] if why else 'no reason'}); give the reason the review is skipped. "
                      f"Nothing was written.", file=sys.stderr)
            return 2

    record = resolve(args.target, root)
    if record is None:
        return 1
    # lstrip BOM: a UTF-8 BOM before the first --- silently defeated
    # frontmatter detection (red-team 2026-08-30). A record that is not valid
    # UTF-8 is refused, never rewritten with U+FFFD (fifth code review).
    raw_bytes = record.read_bytes()
    try:
        text_in = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as e:
        print(f"refusing: {record.name} is not valid UTF-8 (byte offset {e.start}); fix the "
              f"file, then run the closer again. Nothing was written.", file=sys.stderr)
        return 2
    if not os.access(record, os.W_OK):
        print(f"refusing: {record.name} is read-only; nothing was written.", file=sys.stderr)
        return 1
    lines = rv.split_lines(text_in.lstrip("\ufeff"))   # at \n only (batch 9)
    # an old-Mac record (lone \r endings) is read at \r and written back with \r
    eol = "\r" if "\n" not in text_in and "\r" in text_in else "\n"

    # frontmatter status (conforming records only)
    status_ln = None
    if lines and lines[0].strip() == "---":
        for i, line in enumerate(lines[1:60], 1):
            if line.strip() == "---":
                break
            if re.match(r"status:\s*\S", line):
                status_ln = i
                break
    if status_ln is None:
        print(f"refusing: {record.name} has no frontmatter `status:`. Add the convention's "
              f"frontmatter (workflow, status: in-progress, started, updated) at the top, "
              f"then run the closer again.", file=sys.stderr)
        return 1
    current = lines[status_ln].split(":", 1)[1].strip()
    if args.skip_review is not None and not args.skip_review.strip():
        print("refusing: --skip-review requires a non-empty reason "
              "(the skip itself becomes part of the record)", file=sys.stderr)
        return 2
    # An unclosed fence or HTML comment first, before # Review is read or
    # anything is written:
    # the fence hides every heading after it, so the gate would call a filled
    # review "empty" and a --skip-review rerun would stack sections (code
    # review 2026-12-17). The lint reports the same line; --force-lint cannot
    # carry the close past it, since the review cannot be read.
    bad = rv.unreadable(lines)
    if bad:
        what, at_ = bad
        print(f"rot lint REFUSED the close: [structure] line {at_}: {what} "
              f"({lines[at_ - 1].strip()[:80]}) — close it, then run the closer again. "
              f"Nothing was written.", file=sys.stderr)
        return 3
    # canonical-terminal only: a near-terminal status ("closed"/"done") is an
    # unregistered close — the closer proceeds and canonicalizes it, which is
    # exactly what the close-gate hook's vocabulary note tells the author to do
    if sv.is_terminal(current):
        # A record that went terminal by hand (an Edit of the frontmatter, not this
        # closer) skipped the stamp, the outcome or skip line, and the page. Verify it
        # and refresh the page instead of refusing: measured 2026-09-17, 3 of 5 closes
        # were hand edits, and the close-gate hook now names them and sends the model
        # here. Order (review 2026-09-18): record the skip FIRST when asked, so the
        # lint judges the record as it will stand; then lint; then hold the review gate.
        now_ = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        state, at = rv.gate(lines)
        wrote_skip = False
        stamped = False
        new = lines
        if args.outcome or args.abandon is not None:
            print("note: --outcome/--abandon are ignored on an already-terminal record "
                  "(the closer never rewrites a closed record's outcome; append by hand "
                  "with a dated note if it must change)", file=sys.stderr)
        if state != "ok" and args.skip_review:
            skip_line = (f"Review: skipped — {args.skip_review.strip()} "
                         f"({now_[:10]}; recorded by close-workflow.py --skip-review)")
            new = insert_skip(lines, skip_line)
            for i, line in enumerate(new[1:60], 1):
                if line.strip() == "---":
                    break
                if re.match(r"updated:\s*", line):
                    new[i] = f"updated: {now_}"  # the record changed; say when
                    stamped = True
                    break
            # the scaffold placeholder is stale text once a real skip sits beside it
            new = rv.split_lines("\n".join(rv.strip_placeholders(new)).rstrip() + "\n")
            state, at = rv.gate(new)
            wrote_skip = True
        elif args.skip_review:
            print("note: # Review already states a verdict or a recorded skip; --skip-review ignored", file=sys.stderr)
        # Everything is judged on the text as it would be written, and the file
        # is written only when every check passes: a refused close used to
        # leave its skip behind, and each rerun stacked another (code review,
        # 2026-12-17).
        findings = load_lint(scripts_dir)(record, new)
        if findings and not args.force_lint:
            print(f"rot lint REFUSED the verification: {len(findings)} finding(s) on an "
                  f"already-terminal record — reconcile per the convention's correction "
                  f"rules, or rerun with --force-lint and record why. If the finding is an "
                  f"empty `# Review`, `--skip-review \"<reason>\"` records the skip and is "
                  f"the remedy:", file=sys.stderr)
            for kind, n1, a_, n2, b_ in findings:
                print(f"  [{kind}] line {n1}: {a_}", file=sys.stderr)
                if b_:
                    print(f"    ⟂ line {n2}: {b_}", file=sys.stderr)
            print("Nothing was written.", file=sys.stderr)
            return 3
        if state != "ok":
            # a record whose `# Review` is missing altogether (the lint files that as
            # n/a), or one --force-lint carried past the lint: the gate is held here
            why = gate_refusal(state, at, new)
            print(f"review gate REFUSED: {record.name} is already terminal but {why}. "
                  f"The record was not changed, nor the HANDOFF page.", file=sys.stderr)
            return 4
        if wrote_skip:
            if not write_or_report(record, ("\n".join(new).rstrip() + "\n").replace("\n", eol)):
                return 1
            print(f"review: recorded skip — {args.skip_review.strip()}", file=sys.stderr)
        lint_msg = "lint clean" if not findings else f"{len(findings)} lint finding(s) accepted by --force-lint"
        handoff_msg = refresh_page(root, scripts_dir)
        touched = ("recorded skip written" + (", updated: stamped" if stamped else ", no updated: field to stamp")
                   if wrote_skip else "record untouched")
        print(f"verified: {record} already terminal ('{current}') · {lint_msg} · # Review states a verdict or a skip · {touched} · {handoff_msg}")
        for line in record_lessons(record, root):
            print(line)
        return 0
    if sv.classify(current) not in ("open", "parked"):
        print(f"note: current status '{current}' is outside the convention's "
              f"open/parked vocabulary; closing anyway with a canonical "
              f"terminal status", file=sys.stderr)

    if args.abandon is not None and not args.abandon.strip():
        print("refusing: --abandon requires a non-empty reason "
              "(an empty $VAR would have recorded a false completion)", file=sys.stderr)
        return 2

    now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    today = now[:10]

    # review gate: # Review must hold a verdict or a recorded skip (scripts/_review.py)
    state, at = rv.gate(lines)
    # The recorded skip's reason: --skip-review's, else, for an abandoned record,
    # the abandon reason. A dropped plan has nothing to review, and asking for a
    # second reason made the closer refuse it (4.3.0, re-review). A completed
    # close still needs a verdict or --skip-review.
    skip = None
    if args.skip_review:
        skip = (args.skip_review.strip(), "--skip-review")
    elif args.abandon is not None:
        skip = (f"abandon reason: {args.abandon.strip()}", "--abandon")
    wrote_skip = None
    if state != "ok" and skip:
        # the convention's conscious skip, written where a verdict would go, so an
        # autonomous run with no reviewer closes on a recorded skip instead of stalling.
        # Built in memory: the file is written once, after every check passes, so a
        # refused close leaves it as it was (code review 2026-12-17: the skip was
        # written first, and each refused rerun stacked another).
        skip_line = f"Review: skipped — {skip[0]} ({today}; recorded by close-workflow.py {skip[1]})"
        lines = rv.split_lines("\n".join(insert_skip(lines, skip_line)).rstrip() + "\n")
        state, at = rv.gate(lines)
        wrote_skip = skip[0]
    elif args.skip_review:
        print("note: # Review already states a verdict or a recorded skip; --skip-review ignored", file=sys.stderr)
    if state != "ok":
        print(f"review gate REFUSED: {gate_refusal(state, at, lines)}. "
              "The gate checks the record, not the producer. Nothing was written.", file=sys.stderr)
        return 4

    # rot lint before the status flips, on the text as it will stand
    findings = load_lint(scripts_dir)(record, lines)
    if findings and not args.force_lint:
        print(f"rot lint REFUSED the close: {len(findings)} finding(s) — reconcile "
              f"per the convention's correction rules, or rerun with --force-lint "
              f"and record why. Nothing was written:", file=sys.stderr)
        for kind, n1, a, n2, b in findings:
            print(f"  [{kind}] line {n1}: {a}", file=sys.stderr)
            if b:
                print(f"    ⟂ line {n2}: {b}", file=sys.stderr)
        return 3
    if wrote_skip:
        print(f"review: recorded skip — {wrote_skip}", file=sys.stderr)

    # flip the status, bump updated, append outcome/abandon reason
    new_status = "abandoned" if args.abandon is not None else "completed"
    lines[status_ln] = f"status: {new_status}"
    for i, line in enumerate(lines[1:60], 1):
        if line.strip() == "---":
            break  # frontmatter fence: never touch body lines starting 'updated:'
        if re.match(r"updated:\s*", line):
            lines[i] = f"updated: {now}"
            break
    additions = []
    if args.abandon is not None:
        additions.append(f"Abandoned ({today}): {args.abandon.strip()}")
    if args.outcome:
        additions.append(args.outcome.strip())
    if additions:
        # insert INSIDE the Outcome section (any H1-H3 shape, as heading_index
        # finds it), creating it at the record's own heading level when absent; an
        # H1-only match appended a second `# Outcome` to H2 records (review 2026-09-18)
        out_ln = heading_index(lines, "Outcome")
        if out_ln is None:
            lines = insert_section(lines, "Outcome", [])
            out_ln = heading_index(lines, "Outcome")
        out_lvl = heading_level_at(lines, out_ln)
        sc = rv.scan(lines)
        end = next((i for i in range(out_ln + 1, len(lines)) if sc.text_line(i + 1)
                    for h in [rv.heading(sc.vis[i + 1])] if h and h[1] and h[0] <= out_lvl), len(lines))
        insert = []
        for a in additions:
            insert += ["", a]
        lines[end:end] = insert + ([""] if end < len(lines) else [])
    # drop the scaffold's own "(empty until ...)" placeholder: by close time
    # a real verdict sits beside it, and leaving it behind is stale text in a
    # record whose whole job is to be trustworthy. Only a line that is nothing
    # but a placeholder goes (rv.strip_placeholders), never one holding text.
    lines = rv.strip_placeholders(lines)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).rstrip() + "\n"
    # the record as it will stand must still be readable (an --outcome of
    # ``` would open a fence that never closes)
    bad = rv.unreadable(rv.split_lines(text))
    if bad:
        print(f"refusing: the closed record would hold an {bad[0]} (line {bad[1]}), from the "
              f"--outcome or --abandon text. Nothing was written.", file=sys.stderr)
        return 3
    if not write_or_report(record, text.replace("\n", eol)):
        return 1

    # derived page: regenerate when present, create at the first close when
    # absent. Measured 2026-09-15: headless, the skill's "offer to generate it"
    # has nobody to ask, so a fresh project never got the page. Never hand-write
    # it; the hook keeps its never-creates rail. Opt-out: the same preference.
    handoff_msg = refresh_page(root, scripts_dir)

    print(f"closed: {record} -> status: {new_status} · {handoff_msg}")
    for line in record_lessons(record, root):
        print(line)
    if args.force_lint and findings:
        print(f"note: closed over {len(findings)} lint finding(s) by --force-lint — "
              f"record the override reason in the file.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
