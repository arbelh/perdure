"""_paths.py — the ONE definition of where a project's files are.

Every consumer that turns a path into a transcript-folder name, a project
root, a git top or an archive root, or asks whether a path a record names
exists, imports from here (rot-lint, handoff, raw-index, export-session, and
both hooks). Each of these was once computed in two places, and the copies
drifted:

  - the transcript-folder slug: the scripts moved to Claude Code's rule
    (every character outside [A-Za-z0-9] becomes "-") while the pre-compact
    hook kept replacing "/" only, so its fallback looked for a folder that
    does not exist for any path holding "_" or "." (4.3.0);
  - the base for paths a record names: rot-lint resolved them against the
    first .git above the record, handoff against the project root it was
    given, and handoff gated its git use on .git sitting AT that root — so a
    project inside a repo subfolder got two answers about one record (4.3.0);
  - the existence probe: rot-lint guarded Path.exists() against names the
    filesystem cannot hold and handoff did not, so one long backticked token
    crashed handoff's run (2026-12-14).

Definitions:
  project root  the folder holding the record's perdure/ — the parent of the
                OUTERMOST perdure/workflows segment of the record's path
                (lexical, never symlink-resolved: macOS /tmp must not re-home a
                record), the rule the close-gate hook always used
  git top       the nearest folder at or above a start folder holding .git
                (a FILE in a worktree or a submodule, a directory otherwise);
                None when there is none. git is never asked to find one: every
                git call runs through run_git, on this folder only
  archive root  where a session's archive lands for a working folder: the
                nearest folder at or above it holding perdure/, never crossing
                a folder that holds .git; else the folder holding .git (the
                repo top); else the working folder itself — and None for the
                home folder when it holds no perdure/
  project root  (of a folder) the nearest folder at or above it holding
                perdure/, looking no further than the first folder that holds
                .git or the home folder; None when there is none (4.3.0:
                next-adr-id.py run from a subfolder numbered from nothing)

When the project root IS the git top (the usual case) every consumer gets the
same answers it got before this module existed.

Known gap, until one folder-finder serves every consumer: archive_root's walk,
unlike project_root's, does not stop at the home folder. Both reach a
~/perdure folder from a folder under home that holds no perdure/ and no .git
of its own: a session in ~/Documents/budget that has no record there yet
archives into ~/perdure, while the start skill opens its record in
~/Documents/budget/perdure/.
"""
from __future__ import annotations

import functools
import os
import re
import subprocess
import time
from pathlib import Path


def project_slug(cwd) -> str:
    """Claude Code's transcript-folder name for a working folder.

    /Users/you/Dev/my_project.v2 -> -Users-you-Dev-my-project-v2

    Every character outside [A-Za-z0-9] becomes "-", not only "/": measured
    over 72 transcript folders (2026-09-15), `_` and `.` included.
    """
    return re.sub(r"[^A-Za-z0-9]", "-", str(cwd))


def path_exists(p) -> bool:
    """Path.exists() that answers False instead of raising when the name cannot
    be a path on this filesystem. pathlib swallows only ENOENT, ENOTDIR, EBADF
    and ELOOP (and, from Python 3.8, an embedded NUL): a segment over NAME_MAX
    (255 bytes) or a path over PATH_MAX raises ENAMETOOLONG under Python 3.9,
    macOS's /usr/bin/python3, which the close-gate hook runs. One such
    backticked token killed a whole lint run, with no table and no verdict
    (review 2026-09-04, round 5; rot-lint.py's copy of this guard was the fix),
    and a whole HANDOFF run (the lessons test, 2026-12-14), because handoff.py
    lacked the copy rot-lint.py had. A token the filesystem cannot hold does
    not exist. Any other OSError, such as a folder without search permission,
    also answers False. ValueError stays caught, as the copies this replaced
    caught it. The one copy: rot-lint.py, handoff.py and has_git() call it."""
    try:
        return Path(p).exists()
    except (OSError, ValueError):
        return False


def has_git(folder: Path) -> bool:
    """True when the folder holds .git — `.exists()`, not `.is_dir()`: in a git
    worktree or a submodule `.git` is a FILE (the 3.9.1 lesson)."""
    return path_exists(Path(folder) / ".git")


def records_root_of(path) -> Path | None:
    """The project root of a record: the parent of the OUTERMOST perdure/workflows
    segment of its path, or None when the path has no such segment.

    Outermost, matching the close-gate hook's path gate: a pathological path
    holding the segment twice must resolve to the same project every consumer
    keys on (review 2026-08-31). Lexical: the path is made absolute without
    resolving symlinks.
    """
    parts = Path(os.path.abspath(str(path))).parts
    # parts[0] is the anchor ("/"), so i >= 1; the record itself must sit
    # below the workflows segment, hence len - 2
    for i in range(1, len(parts) - 2):
        if parts[i] == "perdure" and parts[i + 1] == "workflows":
            return Path(*parts[:i])
    return None


@functools.lru_cache(maxsize=256)
def _git_top(start: str) -> str:
    cur = Path(start)
    while True:
        if has_git(cur):
            return str(cur)
        if cur.parent == cur:
            return ""
        cur = cur.parent


def _start_folder(start) -> Path:
    d = Path(os.path.abspath(str(start)))
    try:
        if not d.is_dir():
            d = d.parent
    except OSError:
        d = d.parent
    return d


def git_top(start) -> Path | None:
    """The git top for a folder (or a file's folder), or None outside git.

    A walk up for .git (file or dir) over the folder's path as given, then,
    when that finds none, over its real path: a folder reached through a
    symlink from outside its repository. git is not asked. Until 2026-12-22 a
    lexical walk that found nothing asked `git rev-parse --show-toplevel` from
    the start folder, which found that same repository through git's working
    folder (a real path), and also let git discover one by its own rules: a
    GIT_DIR in the environment, or a bare repository the start folder sits in,
    whose config git then read."""
    d = _start_folder(start)
    top = _git_top(str(d)) or _git_top(os.path.realpath(str(d)))
    return Path(top) if top else None


def _git_cwd_top(start) -> str:
    """The repository git itself took when it ran with `start` as its working
    folder, as every script's git call did before 2026-12-22: the nearest .git
    over start's REAL path (git's working folder is one). It differs from
    git_top's lexical answer only when a symlink on the way leads elsewhere."""
    return _git_top(os.path.realpath(str(_start_folder(start))))


# ---------------------------------------------------------------- git
#
# git reads the repository's own .git/config, and some keys there run
# programs. Probed 2026-12-22 on git 2.54 with the commands Perdure runs:
# log.showSignature with gpg.program runs that program on `git log` over a
# signed commit; a partial clone's lazy fetch of a missing object runs
# core.sshCommand (or any transport the config names) on log, show and
# ls-tree; core.fsmonitor runs on a command
# that reads the index (none of Perdure's do; it is off anyway). A -c on the
# command line wins over the repository's config, and the environment closes
# the rest. The 2026-12-22 security review found the pattern in the close-gate
# hook's status check; every git call now runs through run_git.
NO_TRANSPORT = "perdure_none"   # the one transport name GIT_ALLOW_PROTOCOL allows (git_env)
HARDENED_CONFIG = ("-c", "core.fsmonitor=false", "-c", "safe.bareRepository=explicit",
                   "-c", "log.showSignature=false", "-c", f"alias.remote-{NO_TRANSPORT}.command=")


def _folder_id(path):
    try:
        st = os.stat(path)
        return (st.st_dev, st.st_ino)
    except OSError:
        return None


def _worktree_main(top: str):
    """A linked worktree's main checkout, from its .git file ("gitdir:
    <main>/.git/worktrees/<name>"), or None. git writes that file locally
    (`git worktree add`); a clone never carries one. Read only when it is a
    regular file, at most 4 KB."""
    g = os.path.join(top, ".git")
    try:
        if not os.path.isfile(g):
            return None
        with open(g, encoding="utf-8", errors="replace") as f:
            m = re.match(r"gitdir:\s*([^\0]+)", f.read(4096))   # git reads up to a NUL
        if not m:
            return None
        gd = os.path.realpath(os.path.join(top, m.group(1).strip()))
    except (OSError, ValueError):
        return None
    mark = os.sep + ".git" + os.sep + "worktrees" + os.sep
    return gd.split(mark)[0] if mark in gd else None


def _may_be_repository(folder) -> bool:
    """True when folder/.git could be a repository to git: a folder holding a
    HEAD entry, or a regular file starting "gitdir:" (read at most 16 bytes).
    Anything else git rejects."""
    g = os.path.join(str(folder), ".git")
    try:
        if os.path.isdir(g):
            return os.path.lexists(os.path.join(g, "HEAD"))
        if os.path.isfile(g):
            with open(g, "rb") as f:
                return f.read(16).startswith(b"gitdir:")
    except (OSError, ValueError):
        pass
    return False


_REPO_IDS: dict = {}


def _repo_ids(top) -> frozenset:
    """The (device, inode) of the folders whose files belong to a repository
    git may run on from top: top, every folder above it holding .git (a
    submodule's or a nested repository's outer ones), and a linked worktree's
    main checkout. Never the home folder: a home kept as a dotfiles repository
    would otherwise lose ~/.local/bin and ~/bin, and no clone is the home
    folder (Claude, round six); nor the filesystem root (a container built
    with `COPY . /`). An enclosing folder counts only when its .git could be
    a repository (_may_be_repository): an empty .git folder above a project
    dropped a git outside every repository (both reviews, round seven). Kept
    per top for the process."""
    key = os.path.realpath(str(top))
    if key not in _REPO_IDS:
        never = {_folder_id(os.path.realpath(str(Path.home()))), _folder_id(os.path.abspath(os.sep))}
        found = [key] + [str(p) for p in Path(key).parents if _may_be_repository(p)]
        main = _worktree_main(key)
        if main:
            found.append(main)
        _REPO_IDS[key] = frozenset(i for i in map(_folder_id, found) if i and i not in never)
    return _REPO_IDS[key]


_INSIDE: dict = {}


def _inside(path: str, ids: frozenset) -> bool:
    """True when `path`'s real path is one of the folders `ids` names or lies
    below one. Compared by identity, not spelling: macOS folds letter case and
    Unicode form, so a prefix test would miss "/X/Repo/bin". Kept per
    (path, ids) for the process, so a slow mount on PATH costs one call."""
    key = (path, ids)
    if key not in _INSIDE:
        cur, hit = os.path.realpath(path), False
        while True:
            if _folder_id(cur) in ids:
                hit = True
                break
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent
        _INSIDE[key] = hit
    return _INSIDE[key]


def git_env(top) -> dict:
    """The environment git runs in: this process's, minus every GIT_* variable
    (GIT_DIR, GIT_WORK_TREE, GIT_CONFIG_*, GIT_EXEC_PATH, ... would point git
    elsewhere) and minus every PATH entry that is not absolute (an empty or
    relative entry means the working folder, a repository's own files) or
    that lies inside the repository, an enclosing one, or a linked worktree's
    main checkout (_repo_ids; a committed bin/git there ran when an
    environment put <repo>/bin on PATH; Codex, round five). A git found only
    there, tracked or not, is not used: Perdure cannot tell a user's tool
    from a repository's without first trusting some git (recorded decision).
    Plus
    no lazy fetch, no transport, no prompt, no optional locks, and a ceiling
    at the top's parent.

    GIT_NO_LAZY_FETCH exists from git 2.45; an older git ignores it, so
    GIT_ALLOW_PROTOCOL (git 2.6.1+, which overrides any protocol.*.allow in
    the repository's config) allows one name, NO_TRANSPORT. With "none", a
    repository's remote `none::x` and alias.remote-none ran (2026-12-22). A
    repository can still name NO_TRANSPORT itself, through remote.<name>.vcs;
    git then runs `git remote-perdure_none`, which finds no program on an
    absolute PATH entry or in git's own folder unless the user put one there,
    and no alias: alias.remote-perdure_none is not a valid key ("_"), and
    HARDENED_CONFIG empties the subsection form, alias.remote-perdure_none.command
    (git 2.54 runs that one).
    The ceiling matters when the top's .git is not a repository (an empty .git
    folder): git would walk on up to an outer one. It is a second layer:
    run_git asks git about the .git first, since git compares the ceiling with
    its own spelling of the path (letter case, Unicode form), and splits the
    list at os.pathsep, so a parent whose path holds one gets no ceiling."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    ids = _repo_ids(top)
    env["PATH"] = os.pathsep.join(p for p in env.get("PATH", os.defpath).split(os.pathsep)
                                  if p and os.path.isabs(p) and not _inside(p, ids))
    env.update(GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL=NO_TRANSPORT, GIT_TERMINAL_PROMPT="0",
               GIT_OPTIONAL_LOCKS="0")
    parent = os.path.dirname(os.path.realpath(str(top)))
    if os.pathsep not in parent:
        env["GIT_CEILING_DIRECTORIES"] = parent
    return env


def _git_exe(env: dict) -> str:
    """git's absolute path: the first executable file named git (git.exe on
    Windows) in env's PATH entries, which git_env left absolute and outside
    the repository; FileNotFoundError when there is none, as when git is not
    installed. Never a name for the operating system to look up: with PATH
    empty or relative, that lookup read the working folder, and a
    repository's committed `git` ran (Codex, round four). Not shutil.which:
    on Windows before Python 3.12 it searches the current folder first, even
    with a path given (an automated security review, round five)."""
    names = ("git.exe", "git") if os.name == "nt" else ("git",)
    for d in env.get("PATH", "").split(os.pathsep):
        if not (d and os.path.isabs(d)):
            continue
        for n in names:
            exe = os.path.join(d, n)
            if os.path.isfile(exe) and os.access(exe, os.X_OK):
                return exe
    raise FileNotFoundError("git")


_STOPS: dict = {}
_BARE: dict = {}


def _deadline_left(t_end: float, argv) -> float:
    left = t_end - time.monotonic()
    if left <= 0:
        raise subprocess.TimeoutExpired(argv, 0)
    return left


def _git_says_repository(exe, top, gitdir, env, t_end) -> bool:
    """git's own answer to whether `gitdir` is a repository: `git -C <top>
    --git-dir=<gitdir> rev-parse --git-dir`, named, so no discovery, and run
    in top so a deleted working folder of this process does not fail it."""
    argv = [exe, *HARDENED_CONFIG, "-C", top, "--git-dir=" + gitdir, "rev-parse", "--git-dir"]
    r = subprocess.run(argv, capture_output=True, timeout=_deadline_left(t_end, argv), check=False, env=env)
    return r.returncode == 0


def _git_stops_at(exe, top: str, env: dict, t_end) -> bool:
    """True when git takes top/.git for a repository, so that git run at or
    below top stops there; asked of git itself (_git_says_repository), once
    per top in a process, a refusal (a timeout included) kept for the
    process. A check in Python read the .git the way git's is_git_directory
    does and drifted from it: a padded commondir passed it, and a FIFO as HEAD
    blocked it before any timeout (Codex, round two)."""
    if top not in _STOPS:
        try:
            _STOPS[top] = _git_says_repository(exe, top, os.path.join(top, ".git"), env, t_end)
        except (OSError, ValueError, subprocess.SubprocessError):
            _STOPS[top] = False
    return _STOPS[top]


def _bare_on_the_way(exe, cwd: str, top: str, env: dict, t_end):
    """A folder from cwd up to top (top excluded) that git takes for a bare
    repository, or cwd itself when it does not lie under top; None otherwise.
    git before 2.38 knows no safe.bareRepository, so from cwd it would take
    such a folder, committed as ordinary files, over top's .git (Claude,
    round three). A folder is asked about only when it holds a HEAD and a
    refs, objects or commondir entry (git finds refs and objects through
    commondir too), and git decides (_git_says_repository): a test of names
    alone refused valid projects holding an ordinary HEAD file (round four).
    A folder git could not be asked about counts as one. Each folder's answer
    is kept for the process, as _git_stops_at keeps the top's."""
    cur, stop = os.path.realpath(cwd), os.path.realpath(top)
    while cur != stop:
        if os.path.lexists(os.path.join(cur, "HEAD")) and any(
                os.path.lexists(os.path.join(cur, n)) for n in ("refs", "objects", "commondir")):
            if (top, cur) not in _BARE:
                try:
                    _BARE[(top, cur)] = _git_says_repository(exe, top, cur, env, t_end)
                except (OSError, ValueError, subprocess.SubprocessError):
                    _BARE[(top, cur)] = True
            if _BARE[(top, cur)]:
                return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return cwd
        cur = parent
    return None


def run_git(top, args, *, timeout, text=True, cwd=None):
    """Run `git <HARDENED_CONFIG> -C <cwd or top> <args>` in git_env(top) and
    return the CompletedProcess; raises what subprocess.run raises
    (FileNotFoundError when git is not installed, TimeoutExpired), so each
    caller keeps its own handling. `top` is a folder git_top found; `cwd`, when
    given, a folder at or below it with no .git between (git_out's start), so
    git's search for its repository crosses only folders the walk cleared and
    stops at top's .git, with the ceiling above top as a second layer. git is
    run by its absolute path (_git_exe).

    The call fails (128) without running git when top's .git is not one git
    would stop at (_git_stops_at), or when git takes a folder between cwd and
    top for a bare repository (_bare_on_the_way). Those checks count against
    the timeout. Pathspecs in `args` are relative to the folder git runs in; a
    caller that shows file content passes --no-textconv."""
    top = os.path.abspath(str(top))
    env = git_env(top)
    exe = _git_exe(env)
    argv = [exe, *HARDENED_CONFIG, "-C", os.path.abspath(str(cwd)) if cwd else top, *args]

    def refused(why):
        why = f"fatal: {why}\n"
        return subprocess.CompletedProcess(argv, 128, "" if text else b"", why if text else why.encode())

    t_end = time.monotonic() + timeout
    if not _git_stops_at(exe, top, env, t_end):
        return refused(f"{top} holds no .git that git would stop at")
    if cwd:
        bare = _bare_on_the_way(exe, str(cwd), top, env, t_end)
        if bare:
            return refused(f"{bare}, between the working folder and {top}, is a bare repository to git")
    return subprocess.run(argv, capture_output=True, text=text, timeout=_deadline_left(t_end, argv),
                          check=False, env=env)


def git_out(start, args, timeout=20) -> str:
    """git's stdout, stripped, for git run from `start` (a folder, or a file's
    folder) as its working folder, as every script's git call ran before
    2026-12-22: pathspecs, and git's check of whether a word names a revision
    or a path, read relative to it, with the letter case git's own working
    folder gives. Run through run_git on the repository that folder's real
    path sits in (_git_cwd_top). "" when there is none, when git fails, times
    out or is not installed.

    Reviews of 628e011 measured why git is not run from the top with the
    pathspecs rebased: an escaped prefix turned a folder pathspec into a
    wildcard that no longer matched the files below it, a ':app' folder read
    as pathspec magic, a branch named like a top-level path became ambiguous,
    and a path in the wrong case on a case-insensitive disk matched nothing."""
    top = _git_cwd_top(start)
    if not top:
        return ""
    try:
        r = run_git(top, args, timeout=timeout, cwd=os.path.realpath(str(_start_folder(start))))
    except Exception:
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def _same_folder(a, b) -> bool:
    try:
        return os.path.realpath(str(a)) == os.path.realpath(str(b))
    except OSError:
        return str(a) == str(b)


def project_root(start, home=None) -> Path | None:
    """The project root for a folder: the nearest folder at or above `start`
    holding perdure/ (a directory), or None.

    The walk is lexical (a symlinked folder is not resolved away) and stops
    after the first folder that holds .git — a project never takes its records
    from outside its repository — and after the home folder, never above it.
    None means no project: the caller says so rather than guess one."""
    cur = Path(os.path.abspath(str(start)))
    home = Path(home) if home is not None else Path.home()
    while True:
        try:
            if (cur / "perdure").is_dir():
                return cur
        except OSError:
            pass
        if has_git(cur) or _same_folder(cur, home) or cur.parent == cur:
            return None
        cur = cur.parent


def cursor_slug(path) -> str:
    """Cursor's folder name under ~/.cursor/projects for a workspace path, as
    Grok Build 3.35.11's agent host makes it (cursor-agent-host/dist/main.js):
    every character outside [A-Za-z0-9] becomes "-", a run of "-" becomes one,
    and leading and trailing "-" go. The path as given, never resolved: Cursor
    filed a /var/folders/... workspace as var-folders-..., not private-var-...

    /Users/you/Dev/my-project -> Users-you-Dev-my-project
    /tmp/s/probe.Cu56 -> tmp-s-probe-Cu56; z9_vjjh -> z9-vjjh
    """
    return re.sub(r"-+", "-", re.sub(r"[^A-Za-z0-9]", "-", str(path))).strip("-")


def cursor_chat_name(cid) -> str | None:
    """Cursor's name for a conversation's transcript folder and file
    (agent-transcripts/<name>/<name>.jsonl), as the same code makes it: the id
    through encodeURIComponent, "%" written "_", at most 200 characters, so a
    UUID is itself. None for an id that is not a non-empty string, cannot be
    encoded (a lone surrogate) or would name "." or "..". The name holds no
    path separator."""
    from urllib.parse import quote
    if not isinstance(cid, str) or not cid:
        return None
    try:
        n = quote(cid, safe="-_.!~*'()").replace("%", "_")[:200]
    except UnicodeEncodeError:
        return None
    return n if n not in (".", "..") else None


def archive_root(cwd, home=None) -> Path | None:
    """Where an archive for a session working in `cwd` belongs, or None to skip.

    The nearest folder at or above `cwd` holding perdure/, never crossing a
    folder that holds .git (the repo top is the last folder looked at); else
    the folder holding .git; else `cwd` itself. A session started in a
    subfolder therefore archives into the project root, and no stray perdure/
    appears in the subfolder. The home folder is never made a project: when
    the answer would be home and home holds no perdure/, None.
    """
    start = Path(os.path.abspath(str(cwd)))
    found = None
    cur = start
    while True:
        try:
            if (cur / "perdure").is_dir() or has_git(cur):
                found = cur
                break
        except OSError:
            pass
        if cur.parent == cur:
            break
        cur = cur.parent
    root = found or start
    home = Path(home) if home is not None else Path.home()
    try:
        is_home = os.path.realpath(str(root)) == os.path.realpath(str(home))
    except OSError:
        is_home = str(root) == str(home)
    if is_home and not (root / "perdure").is_dir():
        return None
    return root
