"""_review.py — the ONE reading of a record's `# Review` section.

The closer (close-workflow.py) and the lint (rot-lint.py) both hold the review
gate, and HANDOFF reads ADR bodies with the same scanner. Each tool used to
carry its own copy of this reading, and the copies drifted. The 4.5.0 reviews
then found a long run of shapes that read as a review without being one (the
start skill's `<empty until …>` placeholder, a placeholder in a list item, a
Findings sub-heading such as `## Review 1 of 3`, a pre-reopen verdict, a
fenced or indented verdict example, "Reviewer assigned", an empty `Verdict:`
field), and, once the gate demanded more, real verdicts it refused (an
italic `_Approved_`, a verdict block nested under a reviewer's list item, a
backticked value, a verdict table). Excluding shapes one at a time never
closed, so the gate needs a POSITIVE signal: a review section passes only
when it states a verdict or a recorded skip. That is the contract the
convention always gave ("a verdict or a recorded skip"; "the gate checks the
record, not the producer": any reviewer). Free prose then leaked both ways
however it was tuned (the fourth review and the natural-wording round), so
since batch 7 the closer reads EXPLICIT FORMS only, rules 4.1 to 4.6 below,
each simple enough to test exhaustively; prose is refused by design, with
the line to add.

The reading, in order:

  1. Normalization. Before any match a line is NFKC-folded, its format
     characters (zero-width spaces and joiners) dropped and its whitespace
     runs collapsed; for the signal, emphasis markers (`*`, `_`, `~~`, inline
     HTML emphasis tags), link destinations, autolinks and bare URLs are
     removed too.
  2. One document-order scan, CommonMark-shaped where it matters. The
     frontmatter ends only at a line that is exactly `---` or `...`. A code
     fence (``` or ~~~) opens and closes only when indented 0 to 3 spaces. A
     line indented 4+ spaces is indented code only after a blank line whose
     nearest non-blank line above is not part of a list, or right below
     another code line, and never when its text starts with a list marker.
     Inline, whichever starts first wins: an HTML comment runs to `-->`
     (backticks inside count for nothing); a code span runs to the next
     backtick run of the same length within its paragraph, across lines, a
     list item starting a new paragraph (a stray backtick never hides the
     Verdict bullet below it). A
     line right after a quote line, with no blank between and not starting a
     new block, is part of the quote. An unclosed fence or comment makes the
     record unreadable: the closer refuses (exit 3) and the lint reports it.
  3. Where the review is. The section level S is the shallowest level at
     which a standard section other than Review appears (Goal, Plan,
     Findings, Decisions, Files modified, Open questions, Next step, Outcome);
     with none, the shallowest level of a Review heading. Every heading at
     level S whose text starts with the word Review is a review section,
     their bodies read together. Only when level S has none do nested
     headings named exactly `Review` count, at any level. Headings are ATX,
     indented up to three spaces, outside the frontmatter, fences, comments
     and indented code, their comments removed. A section runs to the next
     heading at its level or shallower.
  4. The signal. A line of a review section gives one when it is outside the
     frontmatter, fences, indented code, comments and quotes, is not one of
     the schema's other fields (OTHER_FIELDS), and it is one of these, with
     emphasis and code-span backticks removed from values. The vocabulary
     (VERDICT_PHRASES, SKIP_VALUE_PHRASES, SKIP_LINE_FORMS, PENDING_MARKERS,
     LABEL_QUALIFIERS, NOT_A_LABEL, the table columns) is defined once, below.
     4.1 A verdict field: `verdict` at the line start (after a list marker),
         qualified only by LABEL_QUALIFIERS, round N, Nth round or a
         parenthetical without a NOT_A_LABEL word (`Verdict (draft):` is
         none), then a colon; its value STARTS with a verdict phrase, or with
         a skip phrase that passes 4.4's skip checks. The clause holding the
         phrase (split at `. `, `; `, ` — `, `, `) has no pending marker and
         no CONDITION_WORDS (`approve after QA` is none), the
         value lists no opposing alternatives (`APPROVE | DENY`, `APPROVE or
         DENY`, `[APPROVE / DENY]`), and `<…>`, `{…}`, `$…` are placeholders;
         a single bracketed phrase (`[PASS]`) counts.
     4.2 A verdict-first line: the line starts (after a list marker and
         symbols) with a verdict phrase followed by the end or a separator
         (`—`, `–`, ` - `, `:` not before a number, `;`, `.`, `,`, `!`, `)`),
         its clause has no pending marker and its sentence no opposing
         alternatives. `Approve after QA.` and `Approved overall.` are not.
     4.3 After a colon: a verdict phrase right after a colon, followed by
         the end or a separator, with 4.2's checks, the line before the colon
         naming a REVIEW_WORD (`Build: passed` is a status), and no
         NOT_A_LABEL word or `?` before the colon in its sentence (`If it
         fails: request changes.`, `Expected verdict: APPROVE` are not).
     4.4 A recorded skip line: the line starts (after a date, if any) with a
         SKIP_LINE_FORM, then a separator or "because", then a reason. A
         skip gets a verdict's checks: no pending marker or `?` in its own
         clause, and a reason that is not conditional (`… only if …`) and not
         only a placeholder or EMPTY_REASONS (`TBD`, `<reason>`), a trailing
         `(date; recorded by …)` aside. A bare `Skipped: …` is not one.
     4.5 A table: a column headed by a VERDICT_COLUMN (no bare Result); each cell below goes
         through 4.1's value check; a table with a LEGEND_COLUMN is no data.
     4.6 The review heading's own text after `Review` and a separator, also
         through 4.1's value check.
     The lint reads a terminal record leniently instead (gate(lenient=True)):
     any line with content that is not a placeholder, pending-only or a
     heading counts too, so whatever the closer accepts the lint accepts;
     but a LINT_PENDING_MARKER (HEAD's list) with no explicit-form signal is
     still "pending".
     A record of more than MAX_LINES lines, a line longer than MAX_LINE or
     more than MAX_BACKTICKS backticks is not read at all (unreadable): the
     work per record stays bounded and such a record fails CLOSED.
  5. A reopen. A line holding `(pre-reopen`, spelled with any hyphen or dash
     (any line of a review section, its heading included, outside fences and
     comments, indented code included, backticks or not) marks one; on a verdict-schema field line (`- **Field**: …`, the
     Verdict line excepted) it is a mention. Below the last marker only
     a signal counts, and not one in a verdict block whose `Reviewed at` is
     earlier than the date on the marker's line. A block runs from a signal
     line to the next signal line, marker or heading (blank lines do not end
     it; lines above the first signal in that stretch belong to it); dates
     come from content lines only and are compared at the finest precision
     both sides carry.
  6. States: "ok" with a signal; else "reopened" after a marker, "pending"
     when a pending marker stands, "empty" with neither, "absent" with no
     review section. Pending words beside a signal never block.
"""
from __future__ import annotations

import bisect
import datetime
import re
import unicodedata

PLACEHOLDER = re.compile(r"[(<\[]\s*empty until\b|^\W*empty until\b", re.I)
_PLACEHOLDER_SPAN = re.compile(r"[(<\[]\s*empty until\b[^)>\]\n]{0,200}[)>\]]?|^\W*empty until\b.*$", re.I)
REOPEN = re.compile(r"\(\s*pre[-\u2010\u2011\u2012\u2013\u2014\u2212]reopen\b", re.I)   # any hyphen or dash

# ---------------------------------------------------------------- the vocabulary
# Every word list the gate reads is defined here ONCE; the patterns below are
# built from these tuples, and nothing else in Perdure spells a verdict word.
VERDICT_PHRASES = {      # by direction: "+" approves, "-" withholds
    "+": ("approve with improvements requested", "approve with improvements", "approved", "approve", "lgtm",
          "passed", "pass", "ship it", "r+", "accepted", "accept", "go"),
    "-": ("not approved", "not acceptable", "not ready", "no-go", "no run", "denied", "deny", "rejected",
          "reject", "requested changes", "request changes", "changes requested", "changes required",
          "needs changes", "revise", "failed", "fail"),
}
# Verdict words that are also ordinary words or labels ("Failed: none",
# "Accept: application/json"): at a line's start (rule 4.2) they count only
# when they stand alone on the line; in a Verdict field or column, always.
ALONE_ONLY_PHRASES = ("pass", "passed", "fail", "failed", "accept", "accepted", "go", "no-go", "no run")
SKIP_VALUE_PHRASES = ("n/a — recorded skip", "skip recorded", "skipped")   # a Verdict value; a reason follows
SKIP_LINE_FORMS = ("review: skipped", "review: waived", "review was skipped", "review skipped",
                   "review was waived", "review waived", "skipped review", "recorded skip")      # a line's start; a reason follows
PENDING_MARKERS = ("pending", "tbd", "todo", "yet", "awaiting", "waiting for", "waiting on", "to be reviewed",
                   "to be approved", "needs a review", "not reviewed", "not been reviewed", "not been approved",
                   "do not close", "deferred", "on hold")
LABEL_QUALIFIERS = ("final", "overall", "re-review", "security", "code", "review", "second", "third")
NOT_A_LABEL = ("pending", "expected", "missing", "due", "no", "not", "awaiting", "draft", "example", "template",
               "proposed", "next", "plan", "todo", "action", "reminder", "question", "option", "options", "if",
               "unless", "until", "once", "when", "will", "should")
# the lint's pending markers on a terminal record, HEAD's (pre-4.5.0) list
# exactly: the lenient reading keeps its check and no more
LINT_PENDING_MARKERS = ("not yet performed", "not yet reviewed", "not yet done", "do not close",
                        "review pending", "pending review", "TBD")
CONDITION_WORDS = ("after", "until", "once", "if", "when", "unless")   # a verdict on a condition is none
PLACEHOLDER_WORDS = ("reason", "why", "skip reason", "the reason", "your reason", "reason here", "explanation",
                     "details", "text", "insert reason")       # a reason that names a reason is none
EMPTY_REASONS = ("tbd", "tba", "todo", "fixme", "pending", "none", "none yet", "n/a", "yet", "not yet", "later",
                 "xxx")                                            # punctuation alone is empty too                                     # a skip reason that is only these is none
REVIEW_WORDS = ("review", "reviews", "reviewer", "reviewers", "reviewed", "re-review", "verdict")   # rule 4.3's label
VERDICT_COLUMNS = ("verdict", "final verdict", "review result", "review status")
LEGEND_COLUMNS = ("meaning", "means", "description", "definition", "explanation", "when", "use", "legend")
OTHER_FIELDS = ("reviewer", "reviewed at", "reviewed sha", "reviewed scope", "critical findings",
                "improvements requested", "disposition")      # the schema's other fields


def _words(phrase: str) -> str:
    """A phrase as a pattern: words joined by spaces or hyphens, a dash by any
    dash or colon, `n/a` with its slash optional, `x:` with space before the colon."""
    toks = [t for t in re.split(r"(\s—\s)|[\s-]+", phrase.strip()) if t]
    out = []
    for t in toks:
        if t.strip() == "—":
            out.append(None)
        else:
            out.append(re.escape(t).replace("/", "/?").replace(r"\:", r"\s*:").replace(":", r"\s*:"))
    pat = ""
    for i, t in enumerate(out):
        if t is None:
            pat += r"\s*[—–:-]+\s*"
        else:
            if i and out[i - 1] is not None:
                pat += r"[\s-]+"
            pat += t
    return pat


def _alt(phrases) -> str:
    return "|".join(_words(p) for p in sorted(phrases, key=len, reverse=True))


def _bounded(phrases) -> re.Pattern:
    return re.compile(r"(?<![\w+-])(?:" + _alt(phrases) + r")(?![\w+])", re.I)


PHRASE = _bounded(VERDICT_PHRASES["+"] + VERDICT_PHRASES["-"])
_ALONE_ONLY = re.compile(r"(?:" + _alt(ALONE_ONLY_PHRASES) + r")\Z", re.I)
_POSITIVE = re.compile(r"(?:" + _alt(VERDICT_PHRASES["+"]) + r")\Z", re.I)
WORD_ANY = PHRASE                       # a mention, for the refusal's near-miss
PENDING = re.compile(r"(?<![\w-])(?:" + _alt(PENDING_MARKERS) + r")(?![\w-])", re.I)
SKIP_VALUE = re.compile(r"(?:" + _alt(SKIP_VALUE_PHRASES) + r")(?![\w])", re.I)
_SKIP_SEP = r"(?:\s*[—–:(.;,]|\s+-\s|\s+because\b)"
SKIP_LINE = re.compile(r"^(?:" + _alt(SKIP_LINE_FORMS) + r")(?=" + _SKIP_SEP + r")(.*)$", re.I)
_QUAL = r"(?:" + _alt(LABEL_QUALIFIERS) + r"|round\s+\d+|\d+(?:st|nd|rd|th)\s+round)"
# rule 1: a verdict field, `Verdict: X`, at the line start
VERDICT_FIELD = re.compile(r"^((?:" + _QUAL + r"\s+){0,3})verdict(\s*\([^()]{0,40}\))?\s*:\s*(.*)$", re.I)
_VERDICT_LABEL = re.compile(r"^([\w' -]{0,40}?)\s*verdict\b[^:\n]{0,40}:", re.I)   # for the near-miss only
_NOT_A_LABEL = re.compile(r"(?<![\w-])(?:" + _alt(NOT_A_LABEL) + r")(?![\w-])|\?", re.I)
# rules 2 and 3: what may follow a verdict phrase (a ':' before a number is a tally)
_AFTER = re.compile(r"\s?(?:$|[—–;.,!)]|:(?!\s?\d)|-\s)")
_CLAUSE = re.compile(r"(?<=[.!?])\s+|;\s+|\s[—–]\s+|,\s+")       # the clause that holds a phrase
_SENTENCE = re.compile(r"(?<=[.!?])\s+|;\s+|\s[—–]\s+")          # where alternatives are looked for
_ALTERNATIVES = re.compile(r"[|/,]|\bor\b", re.I)
_CONDITIONAL = re.compile(r"^\W*(?:only\s+)?(?:" + _alt(CONDITION_WORDS) + r")\b", re.I)
_CONDITION = re.compile(r"(?<![\w-])(?:" + _alt(CONDITION_WORDS) + r")(?![\w-])", re.I)
_EMPTY_WORDS = {tuple(w.split()) for w in EMPTY_REASONS + PLACEHOLDER_WORDS}
_WRAPS = {"<": ">", "{": "}", "[": "]", "(": ")"}
# a date aside at the end of a skip line: `(2026-12-17)`, `(2026-12-17T10:00:00Z)`,
# `(2026-12-17; recorded by close-workflow.py --skip-review)`
_DATE_ASIDE = re.compile(r"\(\s?\d{4}-\d{2}-\d{2}(?:[T ][\d:.]{4,15}(?:Z|[+-]\d{2}:?\d{2})?)?\s?(?:;[^()\n]*)?\)\s?$")
_DATE_TOKEN = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ][\d:.]{4,15}(?:Z|[+-]\d{2}:?\d{2})?)?")   # a date is no reason
# template and shell placeholders: `${A}`, `$(A)`, `$1`, `$@`, `%(a)s`, `%s`, `%A%`, `{{ a }}`, `{% a %}`,
# `<%= a %>`, `#{a}`, `{0}`, `{}`, `<a>`, `[[a]]`; each runs to its own closing mark
_VAR_SPAN = re.compile(r"\$\{[^{}\n]*\}|\$\([^()\n]*\)|\$[\w@*#?!-]+|%\([^()\n]*\)[sdr]|%[sdr](?![\w])|%\w+%|"
                       r"\{\{[^{}\n]*\}\}|\{%[^%\n]*%\}|<%[^%\n]*%>|#\{[^{}\n]*\}|\{[^{}\n]*\}|<[^<>\n]*>|"
                       r"\[\[[^\[\]\n]*\]\]")
_TOKEN = re.compile(r"[^\W_]+(?:/[^\W_]+)?")


def _empty_words(text: str) -> bool:
    """Only EMPTY_REASONS or PLACEHOLDER_WORDS (or nothing), word by word."""
    toks = [t.lower() for t in _TOKEN.findall(text)]
    i = 0
    while i < len(toks):
        if i + 1 < len(toks) and (toks[i], toks[i + 1]) in _EMPTY_WORDS:
            i += 2
        elif (toks[i],) in _EMPTY_WORDS:
            i += 1
        else:
            return False
    return True


def _empty_reason(text: str) -> bool:
    """A skip reason that says nothing: punctuation alone; only EMPTY_REASONS
    or PLACEHOLDER_WORDS (`TBD`, `reason`); `<…>` or `{…}` around anything; a
    variable (`$REASON`, `${SKIP_REASON}`, `{{reason}}`, `%REASON%`, what a
    script with an unset variable leaves); or `[…]`/`(…)` around a
    placeholder word. Tested in code, linear: the nested pattern it replaces
    backtracked exponentially on a run of dots (fifth code review)."""
    core = text.strip().strip(".,;:!?—–-'\" ")
    if _empty_words(core):
        return True
    # only placeholder tokens and empty words left once the placeholders are out
    left = " ".join(c for c in _DATE_TOKEN.sub(" ", _VAR_SPAN.sub(" ", core)).split()
                    if not (c.strip(".,;:!?'\"").startswith("__") and c.strip(".,;:!?'\"").endswith("__")))
    if _empty_words(left.strip("[](){}<>.,;:!?'\" ")):
        return True
    seen = 0
    while core and seen < 8:                       # unwrap, at most a few layers
        seen += 1
        if core.startswith("${") and core.endswith("}") or core.startswith("{{") and core.endswith("}}"):
            inner = core[2:-1] if core.startswith("${") else core[2:-2]
            return bool(re.fullmatch(r"\s*[\w.-]*\s*", inner)) or _empty_words(inner)
        if core[0] in "$%" and re.fullmatch(r"[$%]\w+%?", core):
            return True
        if core[0] in "<{" and core[-1] == _WRAPS[core[0]]:
            return True
        if core[0] in "[(" and core[-1] == _WRAPS[core[0]]:
            core = core[1:-1].strip()
            if _empty_words(core):
                return True
            continue
        break
    return False


empty_reason = _empty_reason      # the closer's up-front check of --skip-review and --abandon


_LINT_PENDING = re.compile(r"(?<![\w-])(?:" + _alt(LINT_PENDING_MARKERS) + r")(?![\w-])", re.I)
_REVIEW_WORD = re.compile(r"(?<![a-z])(?:" + _alt(REVIEW_WORDS) + r")(?![a-z])", re.I)
_VERDICT_COLUMN = re.compile(r"(?:" + _alt(VERDICT_COLUMNS) + r")", re.I)
_LEGEND_COLUMN = re.compile(r"(?:" + _alt(LEGEND_COLUMNS) + r")", re.I)
_OTHER_FIELD = re.compile(r"(?:" + _alt(OTHER_FIELDS) + r")\W*$", re.I)
_HEAD_VALUE = re.compile(r"^review\s*(?::|\s[—–-]\s)\s*(.+)$", re.I)       # rule 6
_LEAD = re.compile(r"^(?:(?:[-+*]|\d{1,3}[.)])\s+)?[^\w+]{0,4}")           # a list marker, symbols
_DATE_LEAD = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T ][\d:.]+\S*)?[^\w]{0,4}")
# A line can give a signal only if it holds one of these (checked before the cleaning)
_MAYBE = re.compile(r"verdict|skip|waived|review|(?<![A-Za-z0-9+-])(?:" + "|".join(
    sorted({re.escape(re.split(r"[\s-]+", p)[0]) for d in VERDICT_PHRASES.values() for p in d},
           key=len, reverse=True)) + ")", re.I)
_DT = r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?"
REVIEWED_AT = re.compile(r"reviewed\W{0,4}at\W{0,8}(" + _DT + ")", re.I)
DATE = re.compile(r"(?<![\d-])(" + _DT + ")")
_SCHEMA_FIELD = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\*\*([^*:]+)(?::\*\*|\*\*\s*:)")
_STANDARD = re.compile(r"^(?:goal|plan|findings|decisions|files modified|open questions|"
                       r"next steps?|outcome)\W*$", re.I)
_REVIEW_TITLE = re.compile(r"^review\b", re.I)
_REVIEW_EXACT = re.compile(r"^review\W*$", re.I)
_HEADING = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*))?$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d{1,9}[.)])(?:[ \t]+|$)")
_THEMATIC = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_QUOTE = re.compile(r"^ {0,3}>")
_TICKS = re.compile(r"`+")
_TABLE_SEP_RE = re.compile(r"\A(?:\|?\s?:?-+:?\s?(?:\|\s?:?-+:?\s?)+\|?|\|\s?:?-+:?\s?\|)\Z")  # whole line


def _table_sep(line: str) -> bool:
    """A table's separator row (`|---|---|`). Matched on the stripped,
    whitespace-collapsed line after a character prefilter: on raw text the
    pattern backtracked over leading whitespace (fifth code review: a 400 KB
    record linted in 66 s and the hook gave up)."""
    t = line.strip()
    if not t or "-" not in t or "|" not in t or t.strip("|:- \t"):
        return False
    return bool(_TABLE_SEP_RE.fullmatch(re.sub(r"\s+", " ", t)))
_WS = re.compile(r"\s+")
# What a close deletes: a line that is nothing but a bracketed placeholder.
_ONLY_PLACEHOLDER = re.compile(
    r"^\s*(?:\(\s*empty until\b[^()]*\)|<\s*empty until\b[^<>]*>|\[\s*empty until\b[^\[\]]*\])\s*$",
    re.I)


def split_lines(text: str) -> list:
    """A record's lines: split at `\n` only, a `\r` before it dropped with
    it. str.splitlines() also splits at U+2028, U+2029, U+0085, \\v and \\f,
    and a close that joined those lines with `\n` rewrote the record (batch
    9); every script that reads a record splits it this way, so line numbers
    agree. A file with no `\n` splits at lone `\r` (old-Mac endings)."""
    if not text:
        return []
    if "\n" not in text and "\r" in text:      # an old-Mac file: lone \r endings
        parts = text.split("\r")
        if parts[-1] == "":
            parts.pop()
        return parts
    parts = text.split("\n")
    if parts[-1] == "":
        parts.pop()
    return [l[:-1] if l.endswith("\r") else l for l in parts]


def norm(text: str) -> str:
    """NFKC, format characters dropped, whitespace runs collapsed (rule 1)."""
    if text.isascii():
        return _WS.sub(" ", text).strip()
    t = unicodedata.normalize("NFKC", text)
    cf = {ord(c): None for c in set(t) if unicodedata.category(c) == "Cf"}
    return _WS.sub(" ", t.translate(cf) if cf else t).strip()


_LINK_DEST = re.compile(r"\]\([^()\[\]\s]*(?:\s+\"[^\"\n]{0,300}\")?\)")
_AUTOLINK = re.compile(r"<(?:[a-z][a-z0-9+.-]{1,31}:|mailto:)[^<>\s]*>", re.I)
_URL = re.compile(r"\b(?:https?|ftp)://\S+", re.I)
_HTML_EMPHASIS = re.compile(r"</?(?:b|strong|em|i|u|mark|span|summary|details)(?:\s[^<>]{0,200})?>", re.I)
_STARS = re.compile(r"\*+|~~")
_STRUCK = re.compile(r"~~[^~\n]*~~")
_UNDERSCORES = re.compile(r"(?<![A-Za-z0-9])_+|_+(?![A-Za-z0-9])")


def clean(text: str) -> str:
    """Rule 1 for the signal: links, URLs, inline HTML emphasis, emphasis and
    placeholders removed. A link destination stops at the next bracket or
    parenthesis, so a line of many `](` stays linear (fourth review); each
    step runs only when its character is on the line."""
    t = norm(text)
    if "](" in t:
        t = _LINK_DEST.sub("] ", t)
    if "<" in t:
        t = _AUTOLINK.sub(" ", t)
        t = _HTML_EMPHASIS.sub(" ", t)
    if "://" in t:
        t = _URL.sub(" ", t)
    if "~~" in t:
        t = _STRUCK.sub(" ", t)          # struck-through text is deleted text (`~~Approved~~`)
    if "*" in t or "~" in t:
        t = _STARS.sub(" ", t)
    if "_" in t:
        t = _UNDERSCORES.sub(" ", t)
    if "mpty until" in t or "MPTY UNTIL" in t.upper():
        t = _PLACEHOLDER_SPAN.sub(" ", t)
    return norm(t)


def code_spans(text: str):
    """[(start, end)] of the inline code spans of one line (single-line form)."""
    runs = [(m.start(), m.end()) for m in _TICKS.finditer(text)]
    nxt, seen = [None] * len(runs), {}
    for i in range(len(runs) - 1, -1, -1):
        k = runs[i][1] - runs[i][0]
        nxt[i] = seen.get(k)
        seen[k] = i
    spans, i = [], 0
    while i < len(runs):
        j = nxt[i]
        if j is None:
            i += 1
            continue
        spans.append((runs[i][0], runs[j][1]))
        i = j + 1
    return spans


def _indent(raw: str) -> int:
    if raw[:1] not in (" ", "\t"):
        return 0
    n = 0
    for c in raw:
        if c == " ":
            n += 1
        elif c == "\t":
            n += 4 - n % 4
        else:
            break
    return n


# ---------------------------------------------------------------- the scan

class Scan:
    """One document-order pass (rule 2). For each 1-based line number: fm,
    fenced, code (indented code), comment (wholly in an HTML comment), quoted;
    segs, the line's pieces outside comments as (kind, text) with kind "text"
    or "code" (a code span's raw text, backticks included); and vis, those
    pieces joined."""

    def __init__(self, lines):
        self.lines = lines
        L = len(lines)
        self.fm, self.fenced, self.markers, self.comment = set(), set(), set(), set()
        self.code, self.quoted, self.in_list = set(), set(), set()
        self.segs, self.vis = {}, {}
        self.unclosed_fence = self.unclosed_comment = None
        self._para, self._runs, self._cl = self._paragraphs(lines), {}, {}
        start = 0
        if lines and lines[0].rstrip() == "---":
            for i in range(1, L):
                if lines[i].rstrip() in ("---", "..."):
                    self.fm = set(range(1, i + 2))
                    start = i + 1
                    break
        for n in range(1, start + 1):
            self.segs[n], self.vis[n] = [], ""
        fence = comment = span = None
        prev_nb = None                       # the nearest non-blank line above
        for n in range(start + 1, L + 1):
            raw = lines[n - 1]
            blank = not raw.strip()
            if fence is not None:
                self.fenced.add(n)
                self.segs[n], self.vis[n] = [], raw
                m = _FENCE.match(raw)
                if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not m.group(2).strip():
                    self.markers.add(n)
                    fence = None
                if not blank:
                    prev_nb = n
                continue
            if comment is None and span is None and not blank:
                m = _FENCE.match(raw)
                if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
                    fence = (m.group(1)[0], len(m.group(1)), n)
                    self.fenced.add(n)
                    self.markers.add(n)
                    self.segs[n], self.vis[n] = [], raw
                    prev_nb = n
                    continue
                if self._is_code(n, raw, prev_nb):
                    self.code.add(n)
                    self.segs[n], self.vis[n] = [("code", raw)], raw
                    prev_nb = n
                    continue
            segs, i = [], 0
            nc = nt = None                   # the next `<!--` and backtick run, cached
            if comment is None and span is None and "`" not in raw and "<!--" not in raw:
                segs, i = [("text", raw)], len(raw) + 1      # nothing inline to resolve
            while i <= len(raw):
                if comment is not None:
                    j = raw.find("-->", i)
                    if j < 0:
                        break
                    comment, i = None, j + 3
                    continue
                if span is not None:
                    if span[0] == n:
                        segs.append(("code", raw[i:span[1]]))
                        i, span = span[1], None
                        continue
                    segs.append(("code", raw[i:]))
                    break
                if nc is None or (nc >= 0 and nc < i):
                    nc = raw.find("<!--", i)
                if nt is None or (nt is not False and nt.start() < i):
                    nt = _TICKS.search(raw, i) or False
                jc, jt = nc, (nt.start() if nt else -1)
                if jc < 0 and jt < 0:
                    segs.append(("text", raw[i:]))
                    break
                if jc >= 0 and (jt < 0 or jc < jt):
                    # at the start of a line an HTML comment is a block and runs
                    # to `-->` wherever it is; mid-line it is one only when it
                    # closes within its paragraph, else it is text
                    if not raw[:jc].strip() and jc <= 3 or self._closes_after(n, jc + 4):
                        segs.append(("text", raw[i:jc]))
                        comment, i = n, jc + 4
                    else:
                        segs.append(("text", raw[i:jc + 4]))
                        i = jc + 4
                    continue
                closer = self._closer(n, nt.end(), nt.end() - nt.start())
                if closer is None:
                    segs.append(("text", raw[i:nt.end()]))
                    i = nt.end()
                    continue
                segs.append(("text", raw[i:jt]))
                span, i = closer, jt
            self.segs[n] = segs
            self.vis[n] = vis = segs[0][1] if len(segs) == 1 else "".join(t for _, t in segs)
            if not segs or not vis.strip() and not blank:
                if not blank:
                    self.comment.add(n)
            # list and quote context (rule 2)
            v = self.vis[n]
            if v.strip():
                if _LIST_ITEM.match(v) or (prev_nb in self.in_list and (_indent(raw) >= 1 or prev_nb == n - 1)):
                    self.in_list.add(n)
                if _QUOTE.match(v) or (n - 1 in self.quoted and not self._block_start(v)):
                    self.quoted.add(n)
            if not blank:
                prev_nb = n
        if fence is not None:
            self.unclosed_fence = fence[2]
        if comment is not None:
            self.unclosed_comment = comment

    def _is_code(self, n, raw, prev_nb) -> bool:
        if _indent(raw) < 4 or _LIST_ITEM.match(raw):
            return False
        if prev_nb is not None and prev_nb in self.code:
            return True
        after_blank = prev_nb is None or prev_nb < n - 1
        return after_blank and (prev_nb is None or prev_nb not in self.in_list)

    @staticmethod
    def _block_start(v: str) -> bool:
        return bool(_HEADING.match(v) or _LIST_ITEM.match(v) or _FENCE.match(v)
                    or _THEMATIC.match(v) or _QUOTE.match(v))

    @staticmethod
    def _paragraphs(lines):
        """A paragraph id per line: a run of lines a code span may cross. A
        blank line, a heading, a fence line or a thematic break stands alone."""
        pid, out, prev_normal = 0, [None], False
        for raw in lines:
            alone = (not raw.strip() or _HEADING.match(raw) or _FENCE.match(raw)
                     or _THEMATIC.match(raw))
            if alone or not prev_normal or _LIST_ITEM.match(raw):     # a list item starts a block
                pid += 1
            out.append(pid)
            prev_normal = not alone
        return out

    def _closes_after(self, n, col) -> bool:
        """Whether a `-->` follows line n, column col, within its paragraph.
        The paragraph's `-->` positions are indexed once."""
        import bisect
        pid = self._para[n]
        lst = self._cl.get(pid)
        if lst is None:
            lst = []
            m = n
            while m > 1 and self._para[m - 1] == pid:
                m -= 1
            while m <= len(self.lines) and self._para[m] == pid:
                j = self.lines[m - 1].find("-->")
                while j >= 0:
                    lst.append((m, j))
                    j = self.lines[m - 1].find("-->", j + 1)
                m += 1
            self._cl[pid] = lst
        return bisect.bisect_left(lst, (n, col)) < len(lst)

    def _closer(self, n, col, k):
        """(line, end col) of the backtick run of exactly k that closes a code
        span opened at line n, column col, within its paragraph; else None.
        The runs of each paragraph are indexed once, by length, as integer
        keys (line << 20 | column), so a search is one bisect (a line of many
        unmatched runs stays linear)."""
        pid = self._para[n]
        idx = self._runs.get(pid)
        if idx is None:
            idx = {}
            m = n
            while m > 1 and self._para[m - 1] == pid:
                m -= 1
            while m <= len(self.lines) and self._para[m] == pid:
                raw = self.lines[m - 1]
                if "`" in raw:
                    for r in _TICKS.finditer(raw):
                        ent = idx.setdefault(r.end() - r.start(), ([], []))
                        ent[0].append(m << 20 | r.start())
                        ent[1].append((m, r.end()))
                m += 1
            self._runs[pid] = idx
        ent = idx.get(k)
        if not ent:
            return None
        j = bisect.bisect_left(ent[0], n << 20 | col)
        return ent[1][j] if j < len(ent[0]) else None

    def text_line(self, n) -> bool:
        return (n not in self.fm and n not in self.fenced and n not in self.comment
                and n not in self.code)

    def plain(self, n) -> str:
        """Line n outside comments, code spans replaced by a space."""
        segs = self.segs.get(n, [])
        if len(segs) == 1 and segs[0][0] == "text":
            return segs[0][1]
        return "".join(t if k == "text" else " " for k, t in segs)

    def withcode(self, n) -> str:
        """Line n outside comments, code spans' backticks removed, text kept."""
        segs = self.segs.get(n, [])
        if len(segs) == 1 and segs[0][0] == "text":
            return segs[0][1]
        return "".join(t if k == "text" else t.replace("`", "") for k, t in segs)


_CACHE = {}


def scan(lines) -> Scan:
    """The scan of `lines`, built once per text: the closer and the lint ask
    for it several times per record (fences, the gate, the placeholders, the
    Outcome heading), and on a 200 KB record each pass costs."""
    key = (len(lines), hash("\n".join(lines)))
    hit = _CACHE.get(key)
    if hit is not None and hit.lines == lines:
        return hit
    if len(_CACHE) > 8:
        _CACHE.clear()
    sc = _CACHE[key] = Scan(list(lines))
    return sc


def fenced_lines(lines):
    """1-based line numbers inside a fence, the fence lines included."""
    return scan(lines).fenced


# A record past these is not read: the closer refuses it and the lint reports
# it, so the work per record stays bounded and a huge record fails CLOSED. The
# largest real record measured is 1,139 lines; its longest line, 2,336 characters.
# The most backticks in a real record: 884.
MAX_LINES = 10_000
MAX_LINE = 20_000
MAX_BACKTICKS = 100_000
MAX_COLONS = 100         # verdicts after a colon tried per line (rule 4.3)


def oversized(lines):
    """(kind, line_no) when the record is past the reading limits, else None."""
    if len(lines) > MAX_LINES:
        return f"more than {MAX_LINES:,} lines, too long to read", MAX_LINES + 1
    ticks = 0
    for n, l in enumerate(lines, 1):
        if len(l) > MAX_LINE:
            return f"a line longer than {MAX_LINE:,} characters, too long to read", n
        ticks += l.count("`")
        if ticks > MAX_BACKTICKS:
            return f"more than {MAX_BACKTICKS:,} backticks, too many to read", n
    return None


def unreadable(lines):
    """(kind, line_no) of a record past the reading limits, or of an unclosed
    fence or HTML comment; else None."""
    big = oversized(lines)
    if big:
        return big
    s = scan(lines)
    if s.unclosed_fence:
        return "unclosed code fence", s.unclosed_fence
    if s.unclosed_comment:
        return "unclosed HTML comment", s.unclosed_comment
    return None


def heading(text):
    """(level, title) of an ATX heading line, else None. Linear: the title is
    taken whole and trimmed in code, never by a backtracking pattern (a
    30 KB run of spaces in a heading timed the close-gate hook out)."""
    m = _HEADING.match(text.rstrip("\r\n"))
    if not m:
        return None
    title = (m.group(2) or "").rstrip(" \t")
    stripped = title.rstrip("#")
    if stripped != title and (not stripped or stripped[-1] in " \t"):
        title = stripped.rstrip(" \t")
    return len(m.group(1)), title.strip()


# ---------------------------------------------------------------- where the review is

def _headings(s: Scan):
    """[(line_no, level, normalized title)] of the H1-H3 headings outside the
    frontmatter, fences, comments and indented code, comments removed."""
    if "_hs" in s.__dict__:
        return s._hs
    out = []
    for n in range(1, len(s.lines) + 1):
        v = s.vis.get(n, "")
        if "#" not in v[:4] or not s.text_line(n) or n in s.quoted:
            continue
        h = heading(v)
        if h and h[0] <= 3:
            out.append((n, h[0], norm(h[1])))
    s._hs = out
    return out


def section_levels(lines, s: Scan = None):
    """{S}: the record's section level (rule 3), or an empty set when it has
    neither a standard section nor a Review heading."""
    s = s or scan(lines)
    hs = _headings(s)
    std = [l for _, l, t in hs if _STANDARD.match(t)]
    if std:
        return {min(std)}
    rev = [l for _, l, t in hs if _REVIEW_TITLE.match(t)]
    return {min(rev)} if rev else set()


def _review_heads(s: Scan):
    if "_heads" in s.__dict__:
        return s._heads
    s._heads = _review_heads_uncached(s)
    return s._heads


def _review_heads_uncached(s: Scan):
    hs = _headings(s)
    lv = section_levels(s.lines, s)
    if not lv:
        return []
    S = min(lv)
    at_s = [(n, l) for n, l, t in hs if l == S and _REVIEW_TITLE.match(t)]
    if at_s:
        return at_s
    return [(n, l) for n, l, t in hs if _REVIEW_EXACT.match(t)]


def headings(lines):
    """[(line_no, level)] of the review headings, 1-based (rule 3)."""
    return _review_heads(scan(lines))


def _section_end(s: Scan, h, lvl):
    n = h
    while n < len(s.lines):
        nxt = n + 1
        v = s.vis.get(nxt, "")
        hd = heading(v) if ("#" in v[:4] and s.text_line(nxt) and nxt not in s.quoted) else None
        if hd and hd[0] <= lvl:
            break
        n = nxt
    return n


def _body_lines(s: Scan):
    if "_body" in s.__dict__:
        return s._body
    s._body = _body_lines_uncached(s)
    return s._body


def _body_lines_uncached(s: Scan):
    seen = set()
    for h, lvl in _review_heads(s):
        seen.update(range(h + 1, _section_end(s, h, lvl) + 1))
    return sorted(seen)


def end_line(lines):
    """0-based index just past the last non-blank line of the LAST review
    section (the heading itself when that section is empty); None without one.
    A skip written here lands below any `(pre-reopen …)` line."""
    s = scan(lines)
    hs = _review_heads(s)
    if not hs:
        return None
    h, lvl = hs[-1]
    last = h
    for n in range(h + 1, _section_end(s, h, lvl) + 1):
        if lines[n - 1].strip():
            last = n
    return last


# ---------------------------------------------------------------- the signal

def _direction(phrase: str) -> str:
    return "+" if _POSITIVE.match(phrase) else "-"


def _opposed(text: str) -> bool:
    """Alternatives that disagree: `APPROVE | DENY`, `APPROVE or DENY`, "APPROVE,
    DENY, or REVISE", `[APPROVE / DENY]`. The alternatives are the parts between
    `|`, `/`, commas and "or" that start with a verdict phrase (after any label
    or bracket); alternatives that agree (`APPROVE / LGTM`) are one verdict."""
    if not _ALTERNATIVES.search(text):
        return False
    seen = set()
    for part in _ALTERNATIVES.split(text):
        part = re.sub(r"^[^\w+]+", "", part.rsplit(":", 1)[-1])
        m = PHRASE.match(part)
        if m:
            seen.add(_direction(m.group(0)))
    return len(seen) > 1


def _first(rx: re.Pattern, text: str) -> str:
    """text up to the first split point of rx."""
    m = rx.search(text)
    return text[:m.start()] if m else text


def _value_ok(value: str, why: list = None) -> bool:
    """Rule 1's value check (also a verdict column's cell and the heading's
    text): the value STARTS with a verdict phrase, in a clause with no pending
    marker, and lists no opposing alternatives; or it starts with a skip
    phrase followed by a reason. Leading brackets and symbols are skipped, so
    `[PASS]` counts and `[APPROVE / DENY]` is a list of choices."""
    def no(reason):
        if why is not None:
            why.append(reason)
        return False
    v = norm(value.replace("*", " ").replace("~~", " "))
    v = re.sub(r"(?<![A-Za-z0-9])_+|_+(?![A-Za-z0-9])", " ", v)
    v = _PLACEHOLDER_SPAN.sub(" ", v).strip().strip("|").strip()
    if re.match(r"[<{$%]", v):
        return no("its Verdict value is a placeholder (`<…>`, `{…}`, `$…`)")
    lead = re.sub(r"^[^\w+]+", "", v)
    if _opposed(v):
        return no("its Verdict value lists opposing alternatives, a template")
    m = PHRASE.match(lead)
    if m:
        if re.match(r"\s*\?", lead[m.end():]):
            return no("its Verdict value is a question")
        clause = _first(_CLAUSE, lead)
        pm = PENDING.search(clause)
        if pm:
            return no(f"its Verdict value holds the pending marker '{pm.group(0)}'")
        cm = _CONDITION.search(clause, m.end())
        if cm:
            return no(f"its Verdict value is conditional ('{cm.group(0)}')")
        return True
    s = SKIP_VALUE.match(lead)
    if s:
        return _skip_ok(lead, s.end(), no)
    pm = PENDING.search(lead)
    if pm:
        return no(f"its Verdict value holds the pending marker '{pm.group(0)}'")
    return no("its Verdict value does not start with a verdict (APPROVE, DENY, PASS, …) or a skip")


def _skip_ok(text: str, end: int, no) -> bool:
    """A skip phrase at the start of text, ending at end: the clause that
    holds it has no pending marker and no `?`, and a reason follows that is
    not conditional and not only a placeholder or pending words (`TBD`,
    `<reason>`, `none yet`). The same check for a Verdict value and a skip
    line (fifth code review: `Review: skipped — TBD` closed)."""
    clause = _first(_CLAUSE, text)
    pm = PENDING.search(clause)
    if pm or "?" in clause:
        return no(f"its skip is pending ('{pm.group(0) if pm else '?'}')")
    # a trailing date aside, `(2026-12-17)` or the closer's own `(2026-12-17;
    # recorded by …)`, is no reason: strip it first, then a reason must be left
    rest = text[end:]
    for _ in range(4):                                   # `(date) (date; recorded by …)` too
        stripped = _DATE_ASIDE.sub("", rest, count=1).rstrip()
        if stripped == rest.rstrip():
            break
        rest = stripped
    rest = re.sub(r"^\s*(?:[—–:(.;,-]|because\b)\s*", "", rest, count=1)
    if not re.search(r"\w", rest):
        return no("its skip gives no reason")
    if _CONDITIONAL.match(rest):
        return no("its skip is only conditional")
    if _empty_reason(_first(_CLAUSE, rest)) or _empty_reason(rest):
        return no("its skip reason is a placeholder or pending words")
    return True


def _strip_lead(t: str) -> str:
    """A cleaned line without its list marker and leading symbols."""
    return _LEAD.sub("", t, count=1)


class _Line:
    """One cleaned line, with its sentence and clause breaks, pending markers
    and label stop-words found once, so each check on it is a lookup."""

    def __init__(self, t: str):
        self.t = t
        sb = [(x.start(), x.end()) for x in _SENTENCE.finditer(t)]
        cb = [(x.start(), x.end()) for x in _CLAUSE.finditer(t)]
        self.s_starts, self.s_ends = [x for x, _ in sb], [y for _, y in sb]
        self.c_starts, self.c_ends = [x for x, _ in cb], [y for _, y in cb]
        self.pend = list(PENDING.finditer(t))
        self.pend_at = [x.start() for x in self.pend]
        self.stop = list(_NOT_A_LABEL.finditer(t))
        self.stop_at = [x.start() for x in self.stop]
        self.opp = {}

    def _around(self, starts, ends, a, b):
        i = bisect.bisect_right(ends, a) - 1
        lo = ends[i] if i >= 0 else 0
        j = bisect.bisect_left(starts, b)
        hi = starts[j] if j < len(starts) else len(self.t)
        return lo, hi

    def _in(self, at, found, lo, hi):
        k = bisect.bisect_left(at, lo)
        return found[k] if k < len(at) and at[k] < hi else None

    def phrase_ok(self, m, why: list, colon: int = None) -> bool:
        """Rules 2 and 3 after the phrase match m: a separator follows it, its
        clause holds no pending marker, its sentence no opposing alternatives,
        and (rule 3) the text before the colon in its sentence holds no word
        that makes it a plan, a question or a condition (next, plan, if, …)."""
        def no(reason):
            if why is not None and not why:
                why.append(reason)
            return False
        t = self.t
        if not _AFTER.match(t, m.end()):
            return no("a verdict in prose is not read: the verdict must end its phrase "
                      "(`Approved.`, `LGTM — …`), not run on into a sentence")
        s0, s1 = self._around(self.s_starts, self.s_ends, m.start(), m.end())
        c0, c1 = self._around(self.c_starts, self.c_ends, m.start(), m.end())
        pm = self._in(self.pend_at, self.pend, c0, c1)
        if pm:
            return no(f"its clause holds the pending marker '{pm.group(0)}'")
        if s0 not in self.opp:
            self.opp[s0] = _opposed(t[s0:s1])
        if self.opp[s0]:
            return no("it lists opposing verdicts as alternatives, a template")
        if colon is not None:
            g = self._in(self.stop_at, self.stop, s0, colon)
            if g:
                return no(f"'{g.group(0)}' before the colon makes it a plan, a question or a condition")
            if not _REVIEW_WORD.search(t, 0, colon):
                return no("the words before the colon name no review, reviewer or verdict "
                          "(`Build: passed` is a status, not a review)")
        return True


def text_signal(plain: str, withcode: str = None, why: list = None) -> bool:
    """Rules 1 to 4 and 6 on one line's text outside comments: `plain` has its
    code spans blanked, `withcode` keeps their text (for values). `why`
    collects the reason a line that mentions a verdict gives none."""
    withcode = plain if withcode is None else withcode
    probe = withcode if withcode.isascii() else norm(withcode)
    if not _MAYBE.search(probe):
        return False
    p = clean(plain)
    w = p if withcode == plain else clean(withcode)
    if not p and not w:
        return False
    hw = heading(w)
    if hw:
        hp = heading(p)
        p = hp[1] if hp else p
        w = hw[1]
    lp = _strip_lead(p)
    lw = lp if w == p else _strip_lead(w)
    # the schema's other fields (Reviewer … Disposition) never give a signal
    f = _SCHEMA_FIELD.match(norm(plain))
    if f and _OTHER_FIELD.match(norm(f.group(1))):
        return False
    # 4: a recorded skip line, anchored, with a reason (after a date, if any)
    t4 = _DATE_LEAD.sub("", lp, count=1)
    sp = SKIP_LINE.match(t4)
    if sp:
        def no4(reason):
            if why is not None:
                why.append(reason.replace("its skip", "the skip"))
            return False
        if _skip_ok(t4, sp.start(1), no4):
            return True
    elif why is not None and re.match(r"skipped\b", lp, re.I):
        why.append("a bare 'Skipped' line is not a review skip; write `Review: skipped — <reason>`")
    # 1: a verdict field at the line start (its label outside code, its value with code text kept)
    fp = VERDICT_FIELD.match(lp)
    if fp and not _NOT_A_LABEL.search(fp.group(2) or ""):
        fw = VERDICT_FIELD.match(lw)
        if fw and _value_ok(fw.group(3), why):
            return True
    elif fp and why is not None:
        why.append(f"'{fp.group(2).strip()}' makes it no verdict field")
    elif why is not None:
        lab = _VERDICT_LABEL.match(lp)
        if lab:
            why.append(f"'{lab.group(0).strip()}' is not a verdict field: its label may only be qualified "
                       f"by final, overall, round N, … (`Verdict: <your verdict>`)")
    # 6: the review heading's own text
    if hw:
        hf = _HEAD_VALUE.match(w)
        if hf and _value_ok(hf.group(1), why):
            return True
    # 2: a line that starts with a verdict phrase (an ALONE_ONLY_PHRASE only
    #    when nothing but closing punctuation follows it: `PASS`, `**GO.**`)
    line = None
    m = PHRASE.match(lp)
    if m and _ALONE_ONLY.match(m.group(0)) and not re.fullmatch(r"[\s.!)]*", lp[m.end():]):
        if why is not None and not why:
            why.append(f"'{m.group(0)}' at a line's start counts only alone on the line "
                       f"(`{m.group(0).upper()}`); write `Verdict: {m.group(0).upper()}`")
        m = None
    if m:
        line = _Line(lp)
        if line.phrase_ok(m, why):
            return True
    # 3: a verdict phrase right after a colon (at most MAX_COLONS per line are
    #    tried; past them the line gives no signal: the work stays bounded and
    #    fails closed)
    tried = 0
    for c in re.finditer(r":\s*", lp):
        m = PHRASE.match(lp, c.end())
        if m:
            tried += 1
            if tried > MAX_COLONS:
                break
            line = line or _Line(lp)
            if line.phrase_ok(m, why, colon=c.start()):
                return True
    if why is not None and not why and PHRASE.search(lp):
        why.append("a verdict in prose is not read: start the line with it, give it after a colon, "
                   "or write `Verdict: <your verdict>`")
    return False


def _table_rows(s: Scan, eligible, out: set):
    """Rule 5: a table with a column headed Verdict, Final verdict, Result,
    Review result or Review status; each cell below it goes through rule 1's
    value check. A legend (a Meaning, Description, … column) has no data.
    Each table is read once."""
    elig = set(eligible)
    order = sorted(elig)
    i = 0
    while i < len(order):
        n = order[i]
        if (n + 1 not in elig or "|" not in s.plain(n) or not _table_sep(s.plain(n + 1))):
            i += 1
            continue
        cells = [clean(c).lower().strip(" :.") for c in _cells(s.plain(n))]
        m = n + 2
        while m in elig and "|" in s.plain(m):
            m += 1
        col = next((k for k, c in enumerate(cells) if _VERDICT_COLUMN.fullmatch(c)), None)
        if col is not None and not any(_LEGEND_COLUMN.fullmatch(c) for c in cells):
            for r in range(n + 2, m):
                row = _cells(s.withcode(r))
                if col < len(row) and _value_ok(row[col]):   # a header or separator row is no verdict
                    out.add(r)
        while i < len(order) and order[i] < m:      # past the table: each row is read once
            i += 1


def _signal_lines(s: Scan, ns):
    """The lines of ns that give a signal (rules 1 to 6)."""
    out = set()
    eligible = [n for n in ns if s.text_line(n) and n not in s.quoted and s.vis[n].strip()]
    for n in eligible:
        if text_signal(s.plain(n), s.withcode(n)):
            out.add(n)
    _table_rows(s, eligible, out)
    return out


def _cells(line: str):
    t = line.strip()
    if t.startswith("|"):
        t = t[1:]
    if t.endswith("|"):
        t = t[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", t)]


def _is_marker(s: Scan, n) -> bool:
    """Rule 5: `(pre-reopen` on line n (any hyphen or dash), outside the
    frontmatter, fences and comments, indented code included (failing closed
    costs a new verdict); on a verdict-schema field line other than the
    Verdict line it is a mention."""
    if n in s.fm or n in s.fenced or n in s.comment:
        return False
    v = s.vis[n]
    if "reopen" not in (v if v.isascii() else norm(v)).lower():
        return False
    t = norm(v)
    f = _SCHEMA_FIELD.match(t)
    if f and not norm(f.group(1)).lower().startswith("verdict"):
        return False
    return bool(REOPEN.search(t))


def _when(text: str):
    """A comparable moment from an ISO date or timestamp: (date, datetime or None)."""
    d = text[:10]
    dt = None
    if len(text) > 10:
        t = text.replace(" ", "T", 1)
        if t.endswith("Z"):
            t = t[:-1] + "+00:00"
        t = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", t)
        try:
            dt = datetime.datetime.fromisoformat(t)
        except ValueError:
            dt = None
    return d, dt


def _earlier(a: str, b: str) -> bool:
    """a before b, at the finest precision both carry."""
    da, ta = _when(a)
    db, tb = _when(b)
    if ta and tb and (ta.tzinfo is None) == (tb.tzinfo is None):
        return ta < tb
    return da < db


def _content_lines(s: Scan, ns, heads):
    """The lenient reading's lines: any line with content that is not a
    placeholder, not pending-only (a pending marker and no verdict phrase) and
    not a heading (a review heading's own text after `Review` counts)."""
    out = set()
    for n in ns:
        if not s.text_line(n) or not s.vis[n].strip():
            continue
        t = clean(s.withcode(n))
        h = heading(t)
        if h:
            if n not in heads:
                continue
            t = re.sub(r"^review\b\W*", "", h[1], flags=re.I)
        # a field label with nothing after it (`- **Verdict**:`) is no content
        t = re.sub(r"^[^\w]*[\w '()-]{1,40}:\W*$", "", t)
        if re.search(r"\w", t) and (PHRASE.search(t) or not PENDING.search(t)):
            out.add(n)
    return out


def gate(lines, lenient: bool = False):
    """The review gate's reading: (state, line_no) (rule 6). With lenient, the
    lint's reading of a terminal record (batch 7, section 3): any content
    counts that is not a placeholder, pending-only or a heading, besides
    every signal; the closer is strict, so what it accepts the lint accepts.

    state  "absent"   no review section (line_no None)
           "empty"    no signal and no pending marker (line_no: the heading)
           "reopened" a `(pre-reopen` line with no signal below it that
                      counts (its line)
           "pending"  no signal, and a pending marker (its line)
           "ok"       a verdict or a recorded skip is stated (line_no None)
    """
    if oversized(lines):
        return "empty", None                 # not read: the closer and the lint refuse it first
    s = scan(lines)
    key = "_gate_lenient" if lenient else "_gate"
    if key not in s.__dict__:
        setattr(s, key, _gate(s, lenient))
    return getattr(s, key)


def _gate(s: Scan, lenient: bool = False):
    hs = _review_heads(s)
    if not hs:
        return "absent", None
    heads = {h for h, _ in hs}
    ns = _body_lines(s)
    every = sorted(set(ns) | heads)          # a verdict or a marker on a review heading counts
    if "_sig" not in s.__dict__:
        s._sig = _signal_lines(s, every)      # the strict and the lenient reading share it
    sig = set(s._sig)
    if lenient:
        # HEAD's check stays: a pending marker with no explicit-form signal is
        # a finding even beside other content ("Do not close until Dana signs
        # off."); otherwise any content counts
        if not sig:
            pend = next((n for n in ns if s.text_line(n) and _LINT_PENDING.search(s.plain(n))), None)
            if pend:
                return "pending", pend
        sig |= _content_lines(s, every, heads)
    marks = [n for n in every if _is_marker(s, n)]
    if marks:
        m = marks[-1]
        d = DATE.search(norm(s.withcode(m)))
        since = d.group(1) if d else None
        below = [n for n in every if n > m]
        # stretches between markers and headings; each split into blocks at its
        # signal lines, the lines above the first signal joining the first block
        stretches, cur = [], []
        for n in below:
            if s.text_line(n) and n not in s.quoted and heading(s.vis[n]):
                if cur:
                    stretches.append(cur)
                cur = [n]
                continue
            cur.append(n)
        if cur:
            stretches.append(cur)
        for st in stretches:
            starts = [n for n in st if n in sig]
            for i, a in enumerate(starts):
                lo = st[0] if i == 0 else a
                hi = starts[i + 1] if i + 1 < len(starts) else st[-1] + 1
                if since:
                    at = next((x.group(1) for k in range(lo, hi)
                               if s.text_line(k)
                               for x in [REVIEWED_AT.search(norm(s.withcode(k)))] if x), None)
                    if at and _earlier(at, since):
                        continue
                return "ok", None
        return "reopened", m
    if sig:
        return "ok", None
    pend = next((n for n in ns if s.text_line(n) and PENDING.search(s.plain(n))
                 and PENDING.search(clean(s.plain(n)))), None)
    if pend:
        return "pending", pend
    return "empty", hs[0][0]


def near_miss(lines):
    """(line_no, why) of the first review line that mentions a verdict or a
    skip but was not read as one, for the refusal message; None when there
    is none."""
    if oversized(lines):
        return None
    s = scan(lines)
    hs = _review_heads(s)
    if not hs:
        return None
    for n in sorted(set(_body_lines(s)) | {h for h, _ in hs}):
        v = s.vis.get(n, "") or s.lines[n - 1]
        if not (re.search(r"verdict|skipped|waived", v, re.I) or _MAYBE.search(v) and PHRASE.search(clean(v))):
            continue
        if n in s.fenced:
            why = "it is inside a code fence"
        elif n in s.code:
            why = "it is indented code"
        elif n in s.comment:
            why = "it is inside an HTML comment"
        elif n in s.quoted:
            why = "it is quoted"
        else:
            found = []
            if text_signal(s.plain(n), s.withcode(n), found) or not found:
                continue
            why = found[0]
        return n, why
    return None


def strip_placeholders(lines):
    """The lines without the ones that are nothing but a bracketed placeholder:
    any bracket inside the review section; elsewhere only the `(empty until …)`
    shape, which the closer always stripped. Never a fenced, commented, code or
    frontmatter line, nor one that holds other text."""
    s = scan(lines)
    in_review = set(_body_lines(s))
    drop = set()
    for n, l in enumerate(lines, 1):
        if not s.text_line(n) or not _ONLY_PLACEHOLDER.match(l) or s.vis[n].strip() != l.strip():
            continue
        if n in in_review or l.lstrip().startswith("("):
            drop.add(n)
    return [l for n, l in enumerate(lines, 1) if n not in drop]
