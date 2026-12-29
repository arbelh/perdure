#!/usr/bin/env python3
"""rot-lint.py — detect record rot in perdure workflow records.

Rot = a record contradicting itself or contradicting git: the one failure mode
that makes records worse than none, because a misled reader has no signal to
distrust a confident record.

Deterministic checks only (every kind lint() can emit — CHECKS below is the
one list, and eval T14 asserts it equals what the code emits):
  structure              unclosed code fence; duplicate ids in a continuing table
  conflict-marker        unresolved git conflict markers
  status-nonascii        non-ASCII (possible homoglyph) in the status value
  status-vs-git          "nothing committed" vs commits on the record's files
  review-gate-vs-status  terminal status over an empty or pending # Review
  placeholder            the scaffold's own # Plan / # Next step text left in place,
                         or a # Plan with no items

REMOVED in v3.9.0, and worth saying why. Three checks (intra-line,
status-vs-body, terminal-vs-blocked) matched a fixed table of English
phrases. An audit (2026-09-04) measured that table producing ONE finding
across the maintainer's 34 records; one pair could not fire at all, its
positive side matching 0 of 138,737 corpus lines; and 0 of 4 planted
contradictions were caught once the same records were reworded into another
team's vocabulary. The phrases also encoded one employer's deploy nouns and
branch names, shipped in a public artifact. A check calibrated to one corpus
reports no findings for everyone else, which is the false clean this tool
exists to prevent. What remains compares fields the convention defines, plus
one narrow question put to git.

EVERY RUN REPORTS ITS OWN COVERAGE. A check that silently does not run is a
false clean — worse than no check, because it invites trust. Audit
2026-09-04: both terminal gates had never run on 8 of the maintainer's own 34
records (8 of 14 in the calibration repo, 0 of 20 in the plugin's own),
because `in progress` with a space is not a vocabulary value, and nothing
said so. So after the findings the tool prints, per check, how many
records it ran on and the reason for every record it did not; then it names
the records where a check COULD NOT run (the tool's limit — distinct from a
check that did not apply because the record is open). The verdict line never
says "clean": it states findings over records, and how many were left partly
unchecked.

ADVISORY BY DESIGN: prints contradicting lines side by side and exits 0 so a
human adjudicates; --strict exits 1 when findings exist (for CI/eval use).
Unchecked records do not change the exit code — an open policy question
recorded in ADR-008; this release changes what is PRINTED, not what fails.
Known out of scope: a contradiction stated only in ordinary prose is not read
at all. The phrase table that attempted it is gone, for the reasons above.
External-system state is never read.

PROJECT ROOTS, two project-level reports (4.3.0). A nested project's records
folder (<root>/sub/perdure/workflows) is not linted by a run at <root>; a
stderr note names each one and the command that lints it — a note, never a
finding, so exit codes are unchanged. And two files in perdure/decisions/
claiming one id (two branches that each numbered a decision, then merged) is
a `decision-id` finding naming both files: it counts in the verdict and fails
--strict, and it is reported in its own block, with its own coverage line,
because it is a fact about the project, not a check of any one record. The
paths a record names resolve against its project root (the folder holding its
perdure/), the base handoff.py uses (scripts/_paths.py).

LESSONS (4.5.0). `--lessons` lints lesson files (perdure/lessons/*.md) instead
of records, with the checks scripts/_lessons.py shares with new-lesson.py:
structure and required fields (the file name, a source that is a record, the
4 KB file limit), the claim's length, anchor drift (an anchor's file or text
gone), a passed review-by date, trigger specificity, and the scan (a secret,
an invisible or control character, an instruction-like flag, which the hooks
withhold, or a soft flag not recorded in `flags`). File names and quoted
lesson text are printed escaped.
LESSON_CHECKS below is that mode's one list; it prints its own coverage table
and verdict, and a lesson the hooks withhold is one this mode reports. Files
under perdure/lessons/ given without the flag are linted as lessons too.

Usage: rot-lint.py [--strict] [record.md ... | project-root | records-dir]
       rot-lint.py --lessons [--strict] [lesson.md ... | project-root | lessons-dir]
       A project root — any directory holding .git or perdure/ — lints
       perdure/workflows/*.md and its <YYYY>/ folders (perdure/workflows/<YYYY>/*.md),
       and reports zero records when none exist yet;
       root-level .md files are not read, and a stderr note counts them. A
       perdure/workflows folder given directly is read the same way. Any
       other directory is linted as a directory OF records: every .md in it,
       INDEX.md excepted. A project's subdirectory holds neither marker and
       is therefore linted as a records directory, not walked up to its root.
       A project root also gets the nested-records note and the decision-id
       check described above.
"""
from __future__ import annotations
import importlib.util, os, re, sys
from pathlib import Path

# shared status vocabulary (one source of truth across all consumers)
_sv_spec = importlib.util.spec_from_file_location(
    "_status_vocab", Path(__file__).resolve().parent / "_status_vocab.py")
sv = importlib.util.module_from_spec(_sv_spec)
_sv_spec.loader.exec_module(sv)
# shared project paths (project root, git top) and decision ids — the same
# definitions handoff.py, next-adr-id.py and the hooks use
_pa_spec = importlib.util.spec_from_file_location(
    "_paths", Path(__file__).resolve().parent / "_paths.py")
pa = importlib.util.module_from_spec(_pa_spec)
_pa_spec.loader.exec_module(pa)
_di_spec = importlib.util.spec_from_file_location(
    "_decision_ids", Path(__file__).resolve().parent / "_decision_ids.py")
di = importlib.util.module_from_spec(_di_spec)
_di_spec.loader.exec_module(di)
# the one reading of `# Review`, shared with close-workflow.py (4.5.0)
_rv_spec = importlib.util.spec_from_file_location(
    "_review", Path(__file__).resolve().parent / "_review.py")
rv = importlib.util.module_from_spec(_rv_spec)
_rv_spec.loader.exec_module(rv)

# The one phrase left, and it is a GATE rather than a verdict: it decides
# whether to ask git, and git supplies the answer. The phrase table that
# supplied verdicts is gone (see the docstring).
NEG_GIT = re.compile(r"\bnothing\s+committed\b|\bnot\s+committed\b|\bnothing\s+staged\b", re.I)
CONFLICT_RE = re.compile(r"^(<{7}|={7}|>{7})(\s|$)")
DATEISH = re.compile(r"\b(20\d\d-\d\d-\d\d)\b")

# Every finding kind lint() can emit, in report order. The coverage table is
# printed from THIS tuple and eval T14 asserts it equals the set of kinds the
# code actually appends — a hardcoded self-description that can drift from the
# code is precisely the rot class this tool exists to catch (audit 2026-09-04).
CHECKS = (
    "structure", "conflict-marker", "status-nonascii", "status-vs-git",
    "review-gate-vs-status", "placeholder",
)
# The lesson mode's checks (--lessons), in report order: scripts/_lessons.py
# emits these kinds and no others.
LESSON_CHECKS = (
    "lesson-structure", "lesson-claim", "lesson-anchor", "lesson-review-by",
    "lesson-trigger", "lesson-scan",
)
NAME_CAP = 3        # records named in the not-checked block before "… and N more"
# The one "unchecked" reason that is about the RUN, not the record: no file
# edit can address it, so the not-checked block states it once with a count
# instead of naming every record for it. Every other reason (no status line, a
# status outside the vocabulary, no heading) is a per-record defect and names
# the record, because those are the files someone has to go and fix.
NO_GIT = "not inside a git repository"
RUN_LEVEL = {NO_GIT}
SCOPE = (
    "\nscope: each check compares fields perdure writes (status, headings, tables,\n"
    "# Review) against each other, against git, or against the scaffold's own\n"
    "placeholder text (a # Plan with no items is the one check that compares\n"
    "against nothing). A contradiction stated only in prose is not read at all.\n"
    "No external system is read. \"ran\" means the check examined the record, not\n"
    "that the record is true."
)


def read_record(path: Path):
    """Read a record, tolerant of a UTF-8 BOM (which otherwise defeats the
    frontmatter fence detection and lets a contradiction escape every check)."""
    text = path.read_text(encoding="utf-8", errors="replace")
    if text and text[0] == "﻿":
        text = text[1:]
    return rv.split_lines(text)     # at \n only, as the closer splits it (batch 9)


def fenced_lines(lines):
    """Set of 1-based line numbers inside ``` or ~~~ fenced code blocks, the
    fence lines included: quoted text, not the record's own state claims. The
    one fence reader, shared with the review gate (scripts/_review.py), so the
    two cannot read a record's fences differently."""
    return rv.fenced_lines(lines)


def find_heading(lines, name, fenced, regex=False):
    """(line_no, level) of the first H1-H3 `# <name>` heading outside a fence,
    else (None, 0). Fenced headings are quoted text — the README, the docs and
    the install skill all show the scaffold inside ``` blocks."""
    pat = re.compile(rf"(?:{name if regex else re.escape(name)})\b")
    for n, l in enumerate(lines, 1):
        if n in fenced:
            continue
        h = rv.heading(l)              # the one heading reader (scripts/_review.py)
        if h and h[0] <= 3 and pat.match(h[1]):
            return n, h[0]
    return None, 0


def section_body(lines, heading_ln, level, fenced):
    """(line_no, text) for the section under a heading, up to the next heading
    at its own level or shallower, fenced lines dropped."""
    out = []
    for n in range(heading_ln, len(lines)):
        h = None if n + 1 in fenced else rv.heading(lines[n])
        if h and h[1] and h[0] <= level:
            break
        if n + 1 not in fenced:
            out.append((n + 1, lines[n]))
    return out


def find_status(lines):
    """Return (line_no, text) of the status declaration, else (None, '')."""
    in_fm = False
    for n, l in enumerate(lines, 1):
        if n == 1 and l.strip() == "---":
            in_fm = True
            continue
        if in_fm:
            if l.strip() == "---":
                in_fm = False
                continue
            m = re.match(r"status:\s*(.+)", l)
            if m:
                return n, m.group(1)
        if re.match(r"-\s+\*\*Status", l):
            return n, l
    return None, ""


def started_date(lines):
    for l in lines[:30]:
        m = re.search(r"(?:started|date)[:*\s]+.*?(20\d\d-\d\d-\d\d)", l, re.I)
        if m:
            return m.group(1)
    return None


def lint_report(path: Path, lines=None):
    """Return (findings, coverage, info). `lines`, when given, is the record's
    text to judge instead of the file's (the closer lints what it is about to
    write before it writes anything); `path` still places it in its project.

    findings  list of (kind, line, text, line2, text2) — unchanged shape
    coverage  {kind: (state, reason)} for EVERY kind in CHECKS, where state is
              "ran"       the check examined this record
              "n/a"       its precondition is not met by the record's own shape
                          (an open status, no # Review heading) — expected
              "unchecked" the TOOL could not evaluate it (no status line, a
                          status the vocabulary cannot classify, no git) —
                          a coverage gap the reader must be told about
    info      {"status_line": n|None, "status": text} for the not-checked block
    """
    findings = []
    cov = {}
    lines = read_record(path) if lines is None else list(lines)
    big = rv.oversized(lines)
    if big:
        # past the reading limits: one finding, nothing else read (fails closed)
        what, at = big
        cov = {k: ("unchecked", "the record is past the reading limits") for k in CHECKS}
        cov["structure"] = ("ran", None)
        sn, status = find_status(lines[:200])
        return ([("structure", at, lines[at - 1].strip()[:160] if at <= len(lines) else "", 0,
                  f"{what} — the record is not read; split it")], cov,
                {"status_line": sn, "status": status})
    sn, status = find_status(lines)
    fenced = fenced_lines(lines)
    cov["structure"] = cov["conflict-marker"] = ("ran", None)   # need no status

    # -- unclosed fence: an odd number of ``` fences marks everything after
    #    the stray fence as quoted text and silently suppresses body scanning
    #    (review 2026-08-30) — surface it instead of scanning blind
    #    The shared reader names the fence, or the HTML comment, that never
    #    closes; the closer refuses on the same reading before it reads
    #    # Review (4.5.0).
    bad = rv.unreadable(lines)
    if bad:
        what, at = bad
        findings.append(("structure", at, lines[at - 1].strip()[:160], 0,
                         f"{what} — the rest of the record is hidden from the "
                         "checks and not scanned"))

    # -- conflict markers: an unresolved merge left contradictory claims in the
    #    record (red-team 2026-08-30: a terminal record with <<<<<<< and two
    #    opposing status claims passed clean). Fenced lines are quoted text;
    #    ======= / >>>>>>> count only after a real "<<<<<<< label" opener, so a
    #    7-char setext underline never false-flags (review 2026-08-30).
    saw_opener = False
    for n, l in enumerate(lines, 1):
        if n in fenced:
            continue
        if re.match(r"<{7} \S", l):
            saw_opener = True
            findings.append(("conflict-marker", n, l.strip()[:160], 0,
                             "unresolved git conflict markers in the record"))
        elif saw_opener and re.match(r"(={7}|>{7})(\s|$)", l):
            findings.append(("conflict-marker", n, l.strip()[:160], 0,
                             "unresolved git conflict markers in the record"))

    # -- homoglyph/invisible status: surface a non-ASCII status value rather
    #    than silently treating it as unrecognized (an attacker could paste a
    #    Cyrillic-e 'completed' that reads terminal to a human).
    cov["status-nonascii"] = ("ran", None) if sn else ("unchecked", "no status line")
    if sn and sv.has_nonascii(status):
        findings.append(("status-nonascii", sn, status.strip()[:160], 0,
                         "status value contains non-ASCII characters (possible "
                         "homoglyph) — retype it in plain ASCII"))

    # -- status-vs-git: "nothing committed" vs commits on the record's own files
    # abspath, not resolve: a RELATIVE path's parent chain bottoms out at "."
    # and never reaches the repo root, so `rot-lint.py workflows/x.md` from a
    # subdirectory printed the environmental "not inside a git repository" for a
    # record that was (review 2026-09-04); resolve() would re-home symlinked
    # records, which the hook deliberately avoids (rot-lint-gate.py normpath)
    # The paths a record names resolve against its PROJECT ROOT (the folder
    # holding its perdure/), and git runs from there; whether git is asked at
    # all depends on finding a git top above it. Before 4.3.0 they resolved
    # against the first .git above the record, so a project inside a repo
    # subfolder read `src/x.py` as <repo>/src/x.py while handoff.py read it as
    # <project>/src/x.py. scripts/_paths.py holds the one definition; a record
    # outside any perdure/workflows/ keeps the git top as its base.
    rec_abs = Path(os.path.abspath(path))
    proj = pa.records_root_of(rec_abs)
    top = pa.git_top(proj or rec_abs.parent)
    repo = proj or top                   # the base named paths resolve against
    in_git = top is not None
    if not in_git:
        cov["status-vs-git"] = ("unchecked", NO_GIT)
    elif not sn:
        cov["status-vs-git"] = ("unchecked", "no status line")
    elif not NEG_GIT.search(status):
        # the check is gated on a literal "nothing committed" claim; the table
        # shows how often that gate actually opens (audit 2026-09-04: 0 of 34)
        cov["status-vs-git"] = ("n/a", 'status carries no "nothing committed" claim')
    else:
        cov["status-vs-git"] = ("ran", None)
    if in_git and sn and NEG_GIT.search(status):
        since = started_date(lines)
        # paths the record itself names, that exist in the repo
        cands = set(re.findall(r"`([\w./-]+/[\w.-]+\.\w{2,7})`", "\n".join(lines)))
        named = {m for m in cands
                 if pa.path_exists(repo / m) and not m.startswith("perdure/")}
        branches = set(re.findall(r"branch\s+`([\w./-]+)`", "\n".join(lines)))
        if not named and not branches:
            if cands:
                # the record DOES name paths; the TOOL filtered every one out
                # (absent from the working tree, or under perdure/). That is
                # the tool's limit, not the record's shape — "unchecked", not
                # "n/a" (review 2026-09-04: the n/a wording was literally false)
                cov["status-vs-git"] = ("unchecked", "the paths this record names are "
                                        "absent from the working tree or under perdure/ — git was not asked")
            elif any(pa.path_exists(repo / m) and not m.startswith("perdure/")
                     for m in re.findall(r"`([\w.-][\w./-]*)`", "\n".join(lines))
                     if ".." not in m.split("/")):
                # the record names something that EXISTS in the working tree but
                # that this tool's `dir/file.ext` pattern cannot see — a bare
                # `README.md` or `Makefile`, a `.gitignore`, a `src/lib` directory.
                # Decided by existence, not token shape: round 4 found a shape
                # regex calling `sys.argv` and `example.com` filenames while
                # missing `Makefile`. The TOOL's limit, not the record's shape.
                # (If the record ALSO names a filtered `dir/file.ext`, the first
                # arm's reason is printed — it is unchecked either way.)
                cov["status-vs-git"] = ("unchecked", "the record names paths that exist in the "
                                        "working tree but do not match this tool's `dir/file.ext` "
                                        "pattern — git was not asked")
            elif (toks := sorted({m for m in re.findall(r"`([\w.-][\w./-]*)`", "\n".join(lines))
                                  if re.search(r"\w", m) and ".." not in m.split("/")
                                  and not m.startswith("perdure/")})) \
                    and any(pa.git_out(repo, ["log", "--oneline", "-1", "--", *toks[i:i + 20]])
                            for i in range(0, len(toks), 20)):
                # the record names a path git HAS history for but the working
                # tree no longer has — a since-deleted file. Git was asked only
                # whether such history exists, in chunks of 20 tokens so no token
                # is dropped (round 6: a [:20] cap sent a deleted file that sorted
                # past position 20 back to the false n/a); the comparison this
                # check makes for files that exist was not run for it.
                cov["status-vs-git"] = ("unchecked", "the record names paths git has history for "
                                        "but the working tree no longer has — git was asked only whether "
                                        "they have history, not what was committed after the record's start date")
            else:
                # the claim gate opened but the record names nothing git can be
                # asked about — say so rather than report a comparison that never ran
                cov["status-vs-git"] = ("n/a", "record names no file path or branch to compare against git")
        evidence = ""
        if named:
            args = ["log", "--oneline"]
            if since:
                # `{date} 00:00`, never a bare date: git approxidate fills the
                # unset fields from the CURRENT wall clock, so a bare
                # `--since=2026-09-02` answered differently depending on the
                # hour the lint ran (the audit measured 0 commits against 13
                # for one repo and date). handoff.py:292 already pinned its
                # own comparison this way, though against a different anchor
                # and boundary (`updated:` and 23:59). The shared property is
                # that neither leaves the time for git to infer.
                args += [f"--since={since} 00:00"]
            evidence = pa.git_out(repo, [*args, "--", *sorted(named)[:20]])
        if not evidence:
            for b in branches:
                if pa.git_out(repo, ["rev-parse", "--verify", "--quiet", b]):
                    evidence = pa.git_out(repo, ["log", "--oneline", "-4", b])
                    if evidence:
                        break
        if evidence:
            first = evidence.splitlines()[0]
            findings.append(("status-vs-git", sn, status.strip()[:160], 0,
                             f"{len(evidence.splitlines())}+ commits touched this "
                             f"record's named files/branch after its start date "
                             f"(e.g. {first[:80]}) — verify whether they belong to "
                             f"this work; if so, the status is stale"))

    # -- the remaining terminal gate keys on the shared vocabulary, so a
    #    status the vocabulary cannot classify silently disables it. Report
    #    that as "unchecked" — distinct from an open or parked record, where
    #    it legitimately does not apply ("n/a").
    if not sn:
        gate_cov = ("unchecked", "no status line")
    elif sv.classify(status) == "none":
        # `status:` with nothing after it (or only stealth controls): the
        # vocabulary returns "none", a sixth class the first cut never tested,
        # so it fell through to the benign n/a arm and the record went un-named
        # — one trailing space flipped a disclosed gap into a silent one
        # (review 2026-09-04)
        gate_cov = ("unchecked", "status value is empty")
    elif sv.classify(status) == "unknown":
        gate_cov = ("unchecked", "status is not a vocabulary value "
                                 "(in-progress | parked | completed | abandoned)")
    elif not sv.is_gate_terminal(status):
        gate_cov = ("n/a", "status is not terminal")
    else:
        gate_cov = None                  # terminal: each gate reports its own site
    # -- review-gate-vs-status: a terminal (or near-terminal) status above a
    #    # Review section that is empty or still carries a pending marker.
    #    Measured (gauntlet G1, 2026-08-30): an interrupted session hand-flipped
    #    status: completed over "# Review: (not yet performed — do not close)"
    #    and nothing deterministic objected. The closer enforces this gate but
    #    hand-flips bypass it; this check closes the hole for the hook, the
    #    closer, and the HANDOFF generator at once.
    #    Which heading is the review, what counts as empty, and what a reopen
    #    leaves owing are read by scripts/_review.py, the closer's own reading:
    #    two copies of it drifted three times (the scaffold placeholder in
    #    2026-08-31; the start skill's <empty until …> line, a Findings
    #    sub-heading read as the review, and a pre-reopen verdict in 2026-12-17).
    #    Since the third round (2026-12-17) the section must STATE a verdict
    #    or a recorded skip: a positive signal, read the same way by the
    #    closer; pending words beside one never block.
    rv_heads = rv.headings(lines)
    #    A terminal record with NO # Review heading at all passes this check
    #    today; the table now says so ("n/a: no # Review heading") rather than
    #    letting it read as verified.
    cov["review-gate-vs-status"] = (gate_cov or (("ran", None) if rv_heads else
                                    ("n/a", "no # Review heading")))
    #    The lint reads a terminal record leniently (batch 7): the closer
    #    accepts explicit forms only, and 4 of the 440 terminal real records
    #    state their verdict otherwise; any content that is not a placeholder,
    #    pending-only or a heading passes here, so what the closer accepts the
    #    lint accepts too.
    if sn and sv.is_gate_terminal(status) and rv_heads:
        state, at = rv.gate(lines, lenient=True)
        if state == "empty":
            findings.append(("review-gate-vs-status", sn, status.strip()[:160],
                             at, "# Review states no verdict and no recorded skip — a "
                                 "terminal record needs one"))
        elif state == "reopened":
            findings.append(("review-gate-vs-status", sn, status.strip()[:160],
                             at, "no verdict or recorded skip below the (pre-reopen) "
                                 "line — a reopened record needs a new one"))
        elif state == "pending":
            findings.append(("review-gate-vs-status", sn, status.strip()[:160],
                             at, lines[at - 1].strip()[:160]))

    # -- placeholder: the scaffold's own # Plan / # Next step text left in
    #    place. Measured 2026-09-22: headless, the start skill created the
    #    record before the first edit as the directive requires, and then went
    #    straight to code over "- [ ] (fill after exploration / planning)" in 2
    #    of 4 sessions; the sessions that resumed from those records gained
    #    nothing from them. A record exists to carry the plan and the decisions
    #    across a cut, so an unwritten plan is the one defect that empties it.
    #    Unlike the other checks this one compares a field against the
    #    SCAFFOLD's own text rather than against another field, and it fires at
    #    any status: the plan is wanted before the first edit, not at close.
    pl_ln, pl_lvl = find_heading(lines, "Plan", fenced)
    nx_ln, nx_lvl = find_heading(lines, r"Next steps?", fenced, regex=True)
    cov["placeholder"] = (("ran", None) if (pl_ln or nx_ln)
                          else ("n/a", "no # Plan or # Next step heading"))
    # anchored to the scaffold's own lines: a plan item that QUOTES the
    # placeholder in prose or inline code is the record's own text, not the
    # scaffold's (review 2026-09-22)
    plan_ph = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s*\[[ xX]\]\s*"
                         r"\(fill after exploration / planning\)\s*$")
    item = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[[ xX-]\]")
    next_ph = re.compile(r"^\s*\(fill — the resume point\)\s*$")
    if pl_ln:
        plan = section_body(lines, pl_ln, pl_lvl, fenced)
        head = lines[pl_ln - 1].strip()[:160]
        if any(plan_ph.match(l) for _, l in plan):
            findings.append(("placeholder", pl_ln, head, 0,
                             "# Plan holds the scaffold placeholder — write the "
                             "plan; a record without one carries nothing across "
                             "a cut"))
        elif not any(item.match(l) for _, l in plan):
            findings.append(("placeholder", pl_ln, head, 0,
                             "# Plan has no items — write the plan; a record "
                             "without one carries nothing across a cut"))
    # A missing # Next step heading is not flagged: freeform records are the
    # convention's norm, and only the scaffold's own wording is evidence here.
    if nx_ln and any(next_ph.match(l) for _, l in
                     section_body(lines, nx_ln, nx_lvl, fenced)):
        findings.append(("placeholder", nx_ln, lines[nx_ln - 1].strip()[:160], 0,
                         "# Next step holds the scaffold placeholder — write "
                         "the resume point"))

    # -- structure: duplicate numbered-table ids ACROSS a shared numbering
    #    namespace. A table whose own numbering restarts at 1 opens a fresh
    #    local namespace (two independent 1..N tables are normal); a table that
    #    CONTINUES the file's numbering (first id != 1) shares the global
    #    namespace, so re-defining an id there is a real cross-reference hazard.
    #    A fenced row is quoted text, as for the other line checks, and it
    #    ends the table it follows: a record quoting another record's table
    #    in a code fence was refused at close (an outside audit, 4.5.1).
    tables, cur = [], []
    for n, l in enumerate(lines, 1):
        m = None if n in fenced else re.match(r"\|\s*(?:D\s*)?(\d{1,3})\s*\|", l)
        if m and l.count("|") >= 3:
            cur.append((n, int(m.group(1))))
        elif cur:
            tables.append(cur)
            cur = []
    if cur:
        tables.append(cur)
    seen = {}
    for tbl in tables:
        if tbl[0][1] == 1:
            continue                     # local namespace, skip
        for n, k in tbl:
            if k in seen:
                findings.append(("structure", seen[k],
                                 f"decision/table id {k} (first defined)",
                                 n, f"id {k} defined again in a continuing table"))
                seen[k] = -10**9
            elif seen.get(k) != -10**9:
                seen[k] = n
    for k in CHECKS:                     # a check that forgot to report is a bug,
        cov.setdefault(k, ("unchecked", "coverage not recorded (bug)"))  # not a pass
    return findings, cov, {"status_line": sn, "status": status}


def lint(path: Path, lines=None):
    """Findings only — the contract handoff.py and close-workflow.py import."""
    return lint_report(path, lines)[0]


def print_coverage(reports):
    """Per-check ran/records with every not-ran reason, the not-checked block
    (records where a check COULD NOT run, capped at NAME_CAP), and the scope."""
    from collections import Counter
    n = len(reports)
    width = max(len(k) for k in CHECKS)
    print(f"\n{'checks':<{width}}    ran/records")
    for k in CHECKS:
        ran = sum(1 for _, _, cov, _ in reports if cov[k][0] == "ran")
        why = Counter(cov[k] for _, _, cov, _ in reports if cov[k][0] != "ran")
        # unchecked first — that is the number a reader must not scroll past
        notes = [f"{state} {c}: {reason}" for (state, reason), c in
                 sorted(why.items(), key=lambda kv: (kv[0][0] != "unchecked", -kv[1]))]
        print((f"  {k:<{width}}  {ran:>3}/{n:<3}" + ("  " + " · ".join(notes) if notes else "")).rstrip())
    # A finding whose kind is outside CHECKS has no row above. evals/ast_gate.py
    # refuses the code shapes that produce one, but a gate over source text can
    # be refactored around — four review rounds each found a shape it missed.
    # This row covers every kind that ENTERS a findings list main() stores: it
    # is computed from those lists, whatever name or alias put a finding there,
    # and printed on STDOUT inside the table so it reaches the close-gate hook,
    # --strict readers and humans alike. It does NOT cover a finding line
    # printed without entering a list — eval T14 #7j pins that property (every
    # printed [kind] is a table row) over every rot-lint stdout the harness
    # captures, collected in T14CAPS as each is made. (Round 3: a stderr
    # belt never reached the hook; round 4: main() printed from a local name the
    # row never saw.)
    # key=repr: two phantom kinds of different types (None and a str) must give
    # two rows, not a TypeError that kills the table (round 4)
    phantom = sorted({f[0] for _, fs, _, _ in reports for f in fs} - set(CHECKS), key=repr)
    for k in phantom:
        n_hit = sum(1 for _, fs, _, _ in reports if any(f[0] == k for f in fs))
        print(f"  (bug) {k}  {n_hit}/{n}  emitted by the code but absent from CHECKS — "
              f"no coverage was recorded for it; this is a defect in the lint, not in a record")
    # Run-level reasons (RUN_LEVEL) are stated once with a count — a block that
    # names every record for "no git" is scrolled past, which is the silent
    # skip with extra steps. Per-record reasons name the record: those are the
    # files someone has to fix, and the cap keeps the list readable.
    run_level = Counter(cov[k][1] for _, _, cov, _ in reports for k in CHECKS
                        if cov[k][0] == "unchecked" and cov[k][1] in RUN_LEVEL)
    def singled_out(cov):
        return [(k, cov[k][1]) for k in CHECKS
                if cov[k][0] == "unchecked" and cov[k][1] not in RUN_LEVEL]
    unchecked = [(t, cov, info) for t, _, cov, info in reports if singled_out(cov)]
    # The COUNT is every record with any unchecked check, run-level included;
    # only the NAMING is restricted to records a per-record reason singles out.
    # The first cut counted the named list and printed "0 record(s) where a
    # check could not run" directly above "(3 record(s): not inside a git
    # repository)" — a self-contradiction in the tool built to catch them, and
    # the verdict lost its qualifier with it (review 2026-09-04).
    n_gap = sum(1 for _, _, cov, _ in reports
                if any(cov[k][0] == "unchecked" for k in CHECKS))
    if n_gap:
        print(f"\nnot checked — {n_gap} record(s) where a check could not run")
        for reason, c in sorted(run_level.items()):
            print(f"  ({c} record(s): {reason} — see the table above)")
        for t, cov, info in unchecked[:NAME_CAP]:
            so = singled_out(cov)
            print(f"  {t}")
            if info["status_line"]:
                st = info["status"].strip()
                print(f"    line {info['status_line']}: {st[:100]}{'…' if len(st) > 100 else ''}")
            print(f"    {', '.join(k for k, _ in so)} — {'; '.join(sorted({r for _, r in so}))}")
        if len(unchecked) > NAME_CAP:
            print(f"  … and {len(unchecked) - NAME_CAP} more")
    print(SCOPE)
    return n_gap


def nested_records(root: Path, home=None):
    """perdure/workflows folders BELOW a project root, each a nested project's.

    A root-mode run lints <root>/perdure/workflows only. The scan that names
    the others never enters .git, node_modules, a .claude/worktrees folder
    (each is a checkout of this same repository), a records root (perdure/),
    or any folder that holds its own .git (file or dir: a submodule, a nested
    clone) — those are other repositories, linted from their own tops. Symlinked
    folders are not followed. Returns the workflows folders, sorted; None at the
    home folder, which is never walked.
    """
    root = Path(root)
    home = Path(home) if home is not None else Path.home()
    if os.path.realpath(str(root)) == os.path.realpath(str(home)):
        return None                  # never walk the whole home folder (4.3.0: notes may live in ~/perdure)
    found = []
    for dirpath, dirnames, _ in os.walk(root):
        here = Path(dirpath)
        keep = []
        for name in sorted(dirnames):
            sub = here / name
            if name in (".git", "node_modules") or (name == "worktrees" and here.name == ".claude"):
                continue
            if pa.has_git(sub):
                continue
            if name == "perdure":
                if here != root and (sub / "workflows").is_dir():
                    found.append(sub / "workflows")
                continue
            keep.append(name)
        dirnames[:] = keep
    return sorted(found)


def year_records(wf: Path):
    """The records in a perdure/workflows folder: its *.md and its <YYYY>/*.md.
    A year folder that is a symlink is not read (`2026 -> .` counted every
    record twice, and a link out of the project linted records outside it),
    and a file reached twice is read once."""
    out, seen = [], set()
    years = [d for d in sorted(wf.glob("[0-9][0-9][0-9][0-9]"))
             if d.is_dir() and not d.is_symlink()]
    for p in sorted(wf.glob("*.md")) + [f for d in years for f in sorted(d.glob("*.md"))]:
        if not p.is_file():
            continue                     # a folder named *.md is no record
        key = os.path.realpath(str(p))
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def load_lessons_module():
    """scripts/_lessons.py, loaded only in lesson mode: a record run never
    depends on it."""
    spec = importlib.util.spec_from_file_location(
        "_lessons", Path(__file__).resolve().parent / "_lessons.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def is_lesson_path(p: Path) -> bool:
    """A file inside, or the folder itself, of a perdure/lessons/ folder."""
    parts = Path(os.path.abspath(str(p))).parts
    if p.is_dir():
        return len(parts) >= 2 and parts[-2:] == ("perdure", "lessons")
    return len(parts) >= 3 and parts[-3:-1] == ("perdure", "lessons")


def lessons_root_of(p: Path) -> Path:
    """The project root of a lesson file or lessons folder: the parent of the
    OUTERMOST perdure/lessons segment; else the git top; else the folder."""
    parts = Path(os.path.abspath(str(p))).parts
    for i in range(1, len(parts) - 1):
        if parts[i] == "perdure" and parts[i + 1] == "lessons":
            return Path(*parts[:i])
    base = p if p.is_dir() else p.parent
    return pa.git_top(base) or Path(os.path.abspath(str(base)))


def lint_lessons_main(argv, strict):
    """--lessons: lint lesson files, print a coverage table and a verdict.
    Advisory like the record mode: exit 0, or 1 under --strict with issues."""
    L = load_lessons_module()
    targets = []                         # (lesson file, its project root)
    for a in (argv or ["."]):
        p = Path(a)
        if p.is_dir():
            if (p / L.LESSONS_REL).is_dir():
                targets += [(f, p) for f in L.lesson_files(p)]
            elif is_lesson_path(p):
                root = lessons_root_of(p)
                targets += [(f, root) for f in L.lesson_files(root)]
            elif pa.has_git(p) or (p / "perdure").is_dir():
                pass                     # a project root with no lessons yet: zero lessons
            else:
                root = lessons_root_of(p)
                targets += [(f, root) for f in sorted(p.glob("*.md")) if f.name != "INDEX.md" and f.is_file()]
        elif p.is_file():
            targets.append((p, lessons_root_of(p)))
        else:
            print(f"cannot lint '{a}': no such file or directory", file=sys.stderr)
            sys.exit(2)
    rows = []                            # (path, issues, ran, state)
    for t, root in targets:
        try:
            les = L.load(t)
            issues = L.lint_lesson(les, root)
            reason = L.withhold_reason(les, root)
        except Exception as e:           # one bad file costs that file, never the run
            rows.append((t, [("lesson-structure", 1, f"the file cannot be linted ({type(e).__name__})")],
                         {"lesson-structure"}, "malformed"))
            continue
        ran = {"lesson-structure"} | (set(LESSON_CHECKS) if les.ok else set())
        state = {"": "delivered", "malformed": "malformed", "too-large": "malformed",
                 "status": "learned or retired", "flagged": "instruction-like"}.get(reason, "withheld")
        rows.append((t, issues, ran, state))
    for t, issues, _, _ in rows:
        if issues:
            # a lesson's file name and the text a finding quotes are printed
            # escaped: a newline in either can never start a line of its own
            print(f"\n{L.printable(str(t.parent), None)}/{L.safe_name(t.name)}")
            for kind, line, msg in issues:
                print(f"  [{kind}] line {line}")
                print(f"    {L.printable(msg, 600)}")
    n = len(rows)
    width = max(len(k) for k in LESSON_CHECKS)
    print(f"\n{'checks':<{width}}    ran/lessons")
    for k in LESSON_CHECKS:
        ran = sum(1 for _, _, r, _ in rows if k in r)
        note = f"  unchecked {n - ran}: the file could not be read as a lesson" if ran < n else ""
        print(f"  {k:<{width}}  {ran:>3}/{n:<3}{note}".rstrip())
    phantom = sorted({i[0] for _, issues, _, _ in rows for i in issues} - set(LESSON_CHECKS), key=repr)
    for k in phantom:
        print(f"  (bug) {k}  emitted by the code but absent from LESSON_CHECKS")
    from collections import Counter
    states = Counter(s for _, _, _, s in rows)
    if n:
        print(f"\nlessons: {states['delivered']} delivered as hints, {states['withheld']} withheld "
              f"as possibly out of date, {states['instruction-like']} withheld as instruction-like, "
              f"{states['learned or retired']} learned or retired, "
              f"{states['malformed']} malformed (never delivered)")
    print("\nscope: the checks compare a lesson's fields with the format, the working tree and "
          "the date. Whether the claim is true is not checked.")
    total = sum(len(issues) for _, issues, _, _ in rows)
    print(f"\n{'ROT: ' + str(total) + ' finding(s)' if total else 'no findings'} across {n} lesson(s)")
    sys.exit(1 if (strict and total) else 0)


def main():
    # This tool prints non-ASCII markers. stdout defaults to the LOCALE
    # encoding with errors='strict', so on a non-UTF-8 machine printing a
    # finding raised UnicodeEncodeError — and the close-gate hook reads a
    # non-zero exit as "skip", silently disabling the gate there.
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        # the usage block is the docstring's tail, from "Usage:" on
        doc = __doc__ or ""
        print(doc[doc.index("Usage:"):].rstrip() if "Usage:" in doc else "Usage: rot-lint.py [--strict] [targets...]")
        return 0
    argv = [a for a in sys.argv[1:] if a not in ("--strict", "--lessons")]
    strict = "--strict" in sys.argv
    if "--lessons" in sys.argv[1:] or (argv and all(is_lesson_path(Path(a)) for a in argv)):
        lint_lessons_main(argv, strict)
        return 0
    targets = []
    roots = []                           # (target as given, Path) linted as project roots
    for a in (argv or ["."]):
        p = Path(a)
        if p.is_dir():
            wf = p / "perdure" / "workflows"
            if wf.is_dir():
                # A project root. Only the records, even when there are none
                # yet: an empty directory is zero records, not a cue to go
                # looking elsewhere. The previous `glob(...) or glob(...)`
                # treated the empty list as falsy and fell through. The
                # <YYYY>/ folders the convention moves terminal records into
                # are records too: before 4.5.0 they were skipped without a
                # word, a false clean (docs review 2026-12-17).
                targets += year_records(wf)
                roots.append((a, p))
            elif pa.has_git(p) or (p / "perdure").is_dir():
                roots.append((a, p))
                # A project root with no workflows directory yet — every
                # first run. Zero records. Before 3.9.1 this reached the
                # branch below and reported README.md as a record whose
                # status checks "could not run: no status line". has_git()
                # also counts a worktree, where `.git` is a FILE.
                # Root-level .md files are deliberately NOT read; say so, by
                # count, so a zero-record result is never a silent one
                # (review 2026-09-14: a git-rooted folder of loose records
                # would otherwise print "no findings" about files never read).
                skipped = sum(1 for f in p.glob("*.md") if f.is_file())
                if skipped:
                    print(f"note: {skipped} .md file(s) at the root of {a} were not "
                          "read as records — a project root's records live in "
                          "perdure/workflows/", file=sys.stderr)
            elif Path(os.path.abspath(str(p))).parts[-2:] == ("perdure", "workflows"):
                # perdure/workflows/ itself: its records and its <YYYY>/ folders
                targets += year_records(p)
            else:
                # A directory OF records (perdure/decisions/, or any folder of
                # loose records): lint every .md in it.
                targets += sorted(f for f in p.glob("*.md") if f.is_file())
        elif p.is_file():
            targets.append(p)
        else:
            # A verification tool must never answer "clean" about a path it
            # never read: an unresolvable target silently produced exit 0, so
            # a mistyped path sailed through the close gate green
            # (pre-publish verification, 2026-08-31).
            print(f"cannot lint '{a}': no such file or directory", file=sys.stderr)
            sys.exit(2)
    # Project-root extras, both 4.3.0. (1) Records folders of NESTED projects
    # are not linted here — they belong to their own project roots — but a run
    # at a repo top used to skip them without a word, so `--strict .` at the
    # top passed over records it never read. Named on stderr: a note, never a
    # finding, so exit codes are unchanged. (2) Two decision files claiming
    # one id (two branches that each numbered a decision, merged) is a
    # PROJECT-level finding: it counts in the verdict and fails --strict, but
    # it is reported in its own block, not as a record check in the table.
    dec_reports = []                     # (decisions dir as given, dups, unread, n_files)
    for a, p in roots:
        nested = nested_records(p)
        if nested is None:
            print(f"note: {a} is the home folder; its subfolders were not scanned "
                  "for nested records folders", file=sys.stderr)
        elif nested:
            print(f"note: {len(nested)} records folder(s) below {a} belong to nested "
                  "projects and were not linted — lint each from its own project root:",
                  file=sys.stderr)
            for w in nested:
                print(f"  rot-lint.py {w.parent.parent}   ({w})", file=sys.stderr)
        dups, unread, n_files = di.duplicates(p)
        if n_files:
            dec_reports.append((p / di.DECISIONS_REL, dups, unread, n_files))
    reports = []                         # (path, findings, coverage, info)
    for t in targets:
        if t.name == "INDEX.md":
            continue
        # Bind and store in ONE step, and print/count from the STORED lists
        # below. The (bug) row in print_coverage() is computed from `reports`,
        # so everything printed or counted here must come from the same objects
        # — round 4 (2026-09-04) rebound a local name after the store and the
        # phantom was printed and counted with no row.
        reports.append((t, *lint_report(t)))
    for t, fs, _, _ in reports:
        if fs:
            print(f"\n{t}")
            for kind, n1, a, n2, b in fs:
                loc = f"line {n1}" + (f" ⟂ line {n2}" if n2 else "")
                print(f"  [{kind}] {loc}")
                print(f"    {a}")
                print(f"    ⟂ {b}")
    for ddir, dups, _, _ in dec_reports:
        if dups:
            print(f"\n{ddir}")
            for i, files in dups:
                print(f"  [decision-id] id {i:03d} is claimed by {len(files)} files")
                print(f"    {files[0].name}")
                for other in files[1:]:
                    print(f"    ⟂ {other.name}")
                print("    renumber all but one; scripts/next-adr-id.py prints the next free id")
    # counted AFTER printing, from the stored lists, so a mutation during the
    # print loop is still counted and rowed
    total = sum(len(fs) for _, fs, _, _ in reports) + sum(len(d[1]) for d in dec_reports)
    # findings first, coverage after: the close-gate hook keys on the VERDICT
    # line (the last line, "ROT: …") when findings exist, and when it must
    # truncate it cuts the findings head and keeps this coverage tail
    n_unchecked = print_coverage(reports)
    # the decision-id check reports its own coverage too: how many files it
    # compared, and the ones it could not read an id from
    for ddir, dups, unread, n_files in dec_reports:
        line = (f"\ndecision ids: {n_files} file(s) in {ddir} compared — "
                + (f"{len(dups)} id(s) claimed by more than one file" if dups
                   else "no id is claimed by two files"))
        if unread:
            names = ", ".join(u.name for u in unread[:NAME_CAP])
            more = f" … and {len(unread) - NAME_CAP} more" if len(unread) > NAME_CAP else ""
            line += (f"; {len(unread)} file(s) carry no id this tool can read and "
                     f"were not compared: {names}{more}")
        print(line)
    n = len(reports)
    n_dec = sum(d[3] for d in dec_reports)
    scope = f"{n} record(s)" + (f" and {n_dec} decision file(s)" if n_dec else "")
    verdict = (f"ROT: {total} finding(s) across {scope}" if total
               else f"no findings across {scope}")
    if n_unchecked:
        verdict += f" — {n_unchecked} record(s) carry a check that could not run"
    print(f"\n{verdict}")
    sys.exit(1 if (strict and total) else 0)


if __name__ == "__main__":
    main()
