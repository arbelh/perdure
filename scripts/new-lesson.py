#!/usr/bin/env python3
"""
new-lesson.py — write one lesson file, deterministically, or refuse.

A lesson is a corrected belief about how something behaves (the code, a
platform, a tool, a process) that a later task would otherwise repeat. It is
written at close by the agent that did the work (/perdure:close), stored one
per file in perdure/lessons/<YYYY-MM-DD>-<slug>.md, and delivered later only as
an unverified hint. The format and every check live in scripts/_lessons.py,
shared with rot-lint.py --lessons, the closer and the hooks.

Not a lesson: a point already written in the exact file being edited or the
script being run (a sibling file, or data a script parses, does not count); a
choice (it goes under # Decisions); a fact about one task (it stays a finding).

Hard checks refuse the lesson and say what to fix: a claim missing or over
300 characters; --why or --how over 600 characters, or a file over 4 KB; a
source that is not a record in perdure/workflows/ (or in one of its <YYYY>/
folders, where the convention ages terminal records); an anchor whose file is
missing or no longer holds its text, or that points into perdure/; a
command trigger of fewer than two words, holding a shell operator, or
starting with a frequent read-only command (git status, log, diff,
rev-parse ...; npm ls; pip list; ls, cat, grep ...: READ_ONLY_COMMANDS and
READ_ONLY_SUB in _lessons.py); a path glob without three literal characters
in a row, over 200 characters or 8 wildcards; a tool trigger that is not a
full mcp__<server>__<tool> name; `#`, a backtick, a newline or a control
character in a trigger; a control character in any field; text matching a
secret pattern (token formats, credentials in a URL, a password, secret or
token value, a bearer token), or an invisible or default-ignorable
character, anywhere; a correction without what the person said; a fourth
identified lesson from one record (a retired or learned one frees its
slot); a review-by more than 90 days after created; lessons turned off; a
perdure/ or perdure/lessons that is a link, or not a folder (the file is
written through a descriptor on perdure/lessons/, opened a folder at a time
without following a link).

Soft flags are printed and stored in `flags`, in two kinds. Data-like flags
are advisory: numbers or dates in the claim, identifiers that look temporary,
mentions of a live system or a force, a URL, a command framed as an
instruction, a settings change, a gate bypass. Instruction-like flags (skipping
a confirmation or a pause, a standing order, a request for secrecy, a claimed
approval, a fetch piped to a shell) do not refuse the file, but the hooks
withhold the lesson from delivery until it is rewritten as data.

review-by defaults to 90 days after created for a lesson with an anchor, 30
without one, and is refused more than 90 days ahead. The hooks give a lesson
without a readable review-by the same default, and deliver none more than 90
days after its created date, whatever its review-by says: to keep a lesson
longer, check it again and write it anew.

The off switch: `"lessons": false` under "preferences" in
~/.claude/perdure-preferences.json turns off capture (this script refuses),
delivery and the index; PERDURE_LESSONS=off (0, false) in the environment
does the same for one process.

The project is the nearest folder at or above --root (default: the current
folder) holding perdure/, as next-adr-id.py finds it; the script refuses when
there is none.

Usage:
    python3 new-lesson.py <slug> --claim "text" --learned-from KIND --source RECORD
                          [--applies-when "text"] [--status identified]
                          [--path GLOB]... [--command PREFIX]... [--tool NAME]...
                          [--anchor PATH::TEXT]... [--said "text"] [--verified "text"]
                          [--invalidated-by "text"] [--review-by YYYY-MM-DD]
                          [--created YYYY-MM-DD] [--verified-at SHA]
                          [--why "text"] [--how "text"] [--root <project-dir>]

Exit codes: 0 written (prints the path) · 1 refused by a check, or a usage
error · 2 already exists · 3 lessons are turned off.
"""

import argparse
import datetime
import importlib.util
import os
import re
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "_lessons", Path(__file__).resolve().parent / "_lessons.py")
L = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(L)


class Parser(argparse.ArgumentParser):
    """Usage errors exit 1: exit 2 means "already exists"."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def fail(msg: str, code: int = 1) -> int:
    print(f"new-lesson.py: {msg}", file=sys.stderr)
    return code


def flat(s: str) -> str:
    """One line: every run of whitespace, newlines included, becomes one space."""
    return " ".join((s or "").split())


def main() -> int:
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    ap = Parser(
        description="Write one lesson to perdure/lessons/, or refuse with what to fix.")
    ap.add_argument("slug", help="kebab-case lesson slug, e.g. check-forgives-count")
    ap.add_argument("--claim", required=True,
                    help=f"the corrected belief, true on its own, at most {L.CLAIM_MAX} characters, "
                         "its key qualifier inside")
    ap.add_argument("--learned-from", required=True, choices=L.LEARNED_FROM,
                    help="what produced it: a person's correction, a check that failed then "
                         "passed, a repeated mistake, or an investigation")
    ap.add_argument("--source", required=True, metavar="RECORD",
                    help="the record it came from: its file name without .md (2026-12-16-release-4-5-0), "
                         "its slug when one record has it, or its path")
    ap.add_argument("--applies-when", default="", metavar="TEXT",
                    help="when a later task needs it")
    ap.add_argument("--status", default="identified", choices=L.STATUSES,
                    help="identified (delivered, the default), learned (now a check or a "
                         "test), retired")
    ap.add_argument("--path", action="append", default=[], metavar="GLOB",
                    help="a path glob relative to the repository root, three literal characters "
                         "in a row at least (repeatable)")
    ap.add_argument("--command", action="append", default=[], metavar="PREFIX",
                    help="an action-specific command prefix, two words or more, not a read-only "
                         "command such as git status or ls (repeatable)")
    ap.add_argument("--tool", action="append", default=[], metavar="NAME",
                    help="a full MCP tool name, mcp__<server>__<tool> (repeatable)")
    ap.add_argument("--anchor", action="append", default=[], metavar="PATH::TEXT",
                    help="a file and exact text in it the lesson depends on (repeatable)")
    ap.add_argument("--said", default="", metavar="TEXT",
                    help="what a person said, with a pointer to their message; corrections only")
    ap.add_argument("--verified", default="", metavar="TEXT", help="what you checked")
    ap.add_argument("--invalidated-by", default="", metavar="TEXT",
                    help="what would make it false, only when known")
    ap.add_argument("--created", metavar="YYYY-MM-DD", help="default: today")
    ap.add_argument("--review-by", metavar="YYYY-MM-DD",
                    help=f"the delivery cutoff; default: created + {L.REVIEW_DAYS} days with an anchor, "
                         f"+ {L.REVIEW_DAYS_UNANCHORED} without; at most {L.REVIEW_AHEAD_MAX} days after created")
    ap.add_argument("--verified-at", metavar="SHA", help="default: the repository's HEAD")
    ap.add_argument("--why", default="", metavar="TEXT",
                    help=f"the body's **Why.** paragraph, at most {L.PART_MAX} characters")
    ap.add_argument("--how", default="", metavar="TEXT",
                    help=f"the body's **How to apply.** paragraph, at most {L.PART_MAX} characters")
    ap.add_argument("--root", default=".",
                    help="a folder inside the project; the nearest folder at or above it holding "
                         "perdure/ is the project (default: .)")
    args = ap.parse_args()

    if not L.lessons_enabled():
        where = ("PERDURE_LESSONS is off in the environment" if L.env_off()
                 else "\"lessons\": false in ~/.claude/perdure-preferences.json")
        return fail(f"lessons are turned off ({where}); nothing written", 3)

    slug = args.slug.strip().lower()
    if not L.SLUG_RE.fullmatch(slug) or len(slug) > 60:
        return fail(f"invalid slug '{L.printable(args.slug, 80)}' (kebab-case, alphanumeric, <=60 chars)")
    created = (args.created or datetime.date.today().isoformat()).strip()
    cdate = L.parse_date(created)
    if cdate is None:
        return fail(f"--created '{L.printable(created, 40)}' is not a YYYY-MM-DD date")

    start = Path(args.root)
    if not start.is_dir():
        return fail(f"--root '{L.printable(args.root, 200)}' is not a folder")
    root = L.pa.project_root(start)
    if root is None:
        return fail(f"no perdure/ folder at or above {start.resolve()}: run this inside a project "
                    "(the folder that holds perdure/), or pass --root")
    why = L.lessons_dir_problem(root)
    if why:
        return fail(f"{why}: nothing written")
    path = L.lessons_dir(root) / f"{created}-{slug}.md"
    try:
        os.lstat(str(path))
        return fail(f"already exists: {path}", 2)
    except FileNotFoundError:
        pass
    except OSError as e:
        return fail(f"perdure/lessons/ cannot be read ({e.strerror}): nothing written")

    anchors = []
    for a in args.anchor:
        if "::" not in a:
            return fail(f"--anchor '{L.printable(a, 60)}' is not PATH::TEXT")
        p, t = a.split("::", 1)
        anchors.append({"path": p.strip(), "text": t})
    review_by = args.review_by
    if review_by is None:
        rb = L.default_review_by(cdate, bool(anchors))
        if rb is None:
            return fail(f"--created {created} leaves no date for the default review-by: give a real creation date")
        review_by = rb.isoformat()

    src = Path(args.source.strip()).name
    if src.endswith(".md"):
        src = src[:-3]
    stem, _ = L.resolve_source(root, src, aged=True)
    meta = {
        "lesson": slug,
        "status": args.status,
        "learned-from": args.learned_from,
        "claim": flat(args.claim),
        "applies-when": flat(args.applies_when),
        "paths": [p.strip() for p in args.path if p.strip()],
        "commands": [re.sub(r" {2,}", " ", c.strip()) for c in args.command if c.strip()],
        "tools": [t.strip() for t in args.tool if t.strip()],
        "anchors": anchors,
        "said": flat(args.said),
        "verified": flat(args.verified),
        "invalidated-by": flat(args.invalidated_by),
        "source": stem or src,          # a record's slug becomes its dated name
        "created": created,
        "verified-at": (args.verified_at if args.verified_at is not None
                        else L.git_head(root)).strip(),
        "review-by": review_by.strip(),
        "flags": [],
    }
    why, how = args.why.strip(), args.how.strip()
    body_parts = []
    if why:
        body_parts.append("**Why.** " + why)
    if how:
        body_parts.append("**How to apply.** " + how)
    body = "\n\n".join(body_parts)

    problems = L.hard_problems(meta, body, root, aged_source=True)
    rbd = L.parse_date(meta["review-by"])
    latest = min(datetime.date.today(), cdate) + datetime.timedelta(days=L.REVIEW_AHEAD_MAX)
    if rbd is not None and rbd > latest:
        problems.append(("lesson-structure", f"review-by {rbd.isoformat()} is more than {L.REVIEW_AHEAD_MAX} "
                                             f"days ahead (of today, or of created when earlier); the latest is "
                                             f"{latest.isoformat()}. To keep a lesson longer, check it again later "
                                             "and write it anew"))
    for name, text in (("--why", why), ("--how", how)):
        if len(text) > L.PART_MAX:
            problems.append(("lesson-structure", f"{name} is {len(text)} characters; the limit is "
                                                 f"{L.PART_MAX}: keep what a later task needs"))
    src = meta["source"]
    names = {src, src[11:]} if L.DATED_RE.match(src) else {src}
    same = [x for x in L.iter_lessons(root) if x.ok and x.get("source") in names
            and x.get("status") == "identified"]          # a retired or learned lesson frees its slot
    if len(same) >= L.MAX_PER_RECORD:
        problems.append(("lesson-structure",
                         f"record {src} already has {len(same)} identified lessons, the most "
                         f"one record writes ({L.MAX_PER_RECORD}); keep the strongest: retire or delete "
                         "another first if this one is stronger"))
    flags = L.soft_flags(meta, body)
    meta["flags"] = [code for code, _ in flags]
    text = L.dump(meta, body)
    size = len(text.encode("utf-8"))
    if size > L.FILE_MAX:
        problems.append(("lesson-structure", f"the file would be {size} bytes; the limit is {L.FILE_MAX}: "
                                             "shorten the claim, the fields or the body"))
    if problems:
        print(f"new-lesson.py: refused, {len(problems)} problem(s); fix and re-run:",
              file=sys.stderr)
        for kind, msg in problems:
            print(f"  [{kind}] {L.printable(msg, 600)}", file=sys.stderr)
        return 1

    # written through a descriptor on perdure/lessons/, opened a folder at a
    # time without following a link: the file lands in that folder or nowhere
    try:
        dfd = L.open_lessons_dir(root, create=True)
    except L.LessonsDirError as e:
        return fail(f"{e}: nothing written")
    try:
        try:
            fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644,
                         dir_fd=dfd)
        except FileExistsError:
            return fail(f"already exists: {path}", 2)
        except OSError as e:
            return fail(f"cannot create {path}: {e.strerror}")
        try:
            data = memoryview(text.encode("utf-8"))
            while data:
                data = data[os.write(fd, data):]
        except OSError as e:
            os.close(fd)
            try:
                os.unlink(path.name, dir_fd=dfd)
            except OSError:
                pass
            return fail(f"cannot write {path}: {e.strerror}")
        os.close(fd)
    finally:
        os.close(dfd)
    print(path)
    for code, detail in flags:
        kind = "withholds it from delivery" if code in L.INSTRUCTION_FLAGS else "kept"
        print(f"new-lesson.py: flag {code}: {L.printable(detail, 60)!r} — {kind}; check it is stable "
              "and meant as data, or rewrite the lesson", file=sys.stderr)
    if any(code in L.INSTRUCTION_FLAGS for code, _ in flags):
        print("new-lesson.py: note: the hooks withhold this lesson: it reads as an instruction to the "
              "agent. Rewrite it as how something behaves (re-running after deleting the file), or "
              "keep it as a record only.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
