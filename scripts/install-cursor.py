#!/usr/bin/env python3
"""install-cursor.py — install Perdure as a Cursor plugin, for the agent in
Cursor and in the Grok Build desktop app.

Cursor loads a local plugin from a folder in ~/.cursor/plugins/local/ and
follows no link that leaves that folder, so this writes a self-contained copy
there (default ~/.cursor/plugins/local/perdure):
  - skills/ (their scripts/ and references/ links materialized), scripts/,
    templates/, docs/RECORDS-CONVENTION.md (the skills cite it), LICENSE and
    three hooks: hooks/lessons-delivery.py (the lessons), hooks/rot-lint-gate.py
    (the record lint, on Write) and hooks/pre-compact-archive.py (the archive
    before compacting), with everything they import (scripts/ and the lessons
    hook's state helpers);
  - .cursor-plugin/plugin.json, copied from cursor/plugin.json;
  - hooks/cursor-hooks.json, written from cursor/hooks.json, which the manifest
    names, with each command's script made an absolute path into the copy, so
    no hook depends on the folder Cursor runs it in;
  - rules/perdure-records.mdc, an always-apply rule generated from
    templates/AGENTS.user.md, so the records rule cannot differ from it;
  - .perdure-cursor-install.json, the marker. This script replaces or removes
    only a folder that carries it.
The copy holds no .claude-plugin/, hooks.json, hooks/hooks.json or
rules/AGENTS.md: those are the other hosts' files.

The copy is built in a temporary folder beside the destination (.<name>.new-*,
the marker written first, the manifest folder staged under another name), then
swapped in: the earlier copy's .cursor-plugin/ is renamed away, the copy moved
aside (.<name>.old-*), the new one renamed in, and only then its manifest
folder named .cursor-plugin, so a run killed at any step leaves at most one
loadable plugin. The next run removes the marked temporary folders an earlier
run left. When the new copy is in and the old one cannot be removed, the run
warns and exits 0. Every source tree and file must resolve inside this
checkout. Without --dest the destination is the default one; any other folder
needs --dest, and the default is refused when .cursor, plugins, local or
perdure under the home folder is a link; --dest is resolved, its last folder
excepted, and checked as resolved. Before any removal the path is checked:
absolute, a plain name,
at least three folders deep, not the home folder or above it, neither inside
this checkout nor holding it (by the filesystem's own comparison, so another
case on a case-insensitive disk is the same folder), not a link, and carrying
the marker. The destination is spelled as the disk lists it, so on a
case-insensitive disk --dest .../PERDURE over .../perdure is that folder.
Nothing is written outside the destination's parent folder but the user
hooks file: a run may create ~/.cursor, and a temporary file in it while it
writes.

The user hooks file, $HOME/.cursor/hooks.json, gets Perdure's sessionStart,
postToolUse, postToolUseFailure and preCompact entries by default: the same
commands as the copy's hooks/cursor-hooks.json, so they run the copy's hooks
by their absolute paths. HOME is trusted as it is (resolved once); links below it are
refused. Grok Build's Project chats on this machine run on a worker per
repository (`cursor-agent ... worker start --worker-dir REPO`), which runs no
plugin hooks but runs that file, read once when its process starts. The
editor's agent runs it too, beside the plugin's own hooks; the hooks' shared
state gives each lesson, each lint answer and each archive once. An existing file is merged: every other
entry, event and top-level field keeps its value and order. A rewrite
reformats the file (indentation, escapes, number spelling); the values stay
the same, and a merge that changes nothing leaves the file as it was.
Cursor's hooks format has no field for a marker, so an entry is Perdure's
only in those four events, and only when its command is one plain
invocation of one of this destination's hooks for that event: a bare
interpreter name, exactly the hook's path, then plain arguments, so an older
build's entries are recognized too. One with shell syntax added (&&, ;, |, a redirection, $) is
the user's, kept as it is. Perdure's are replaced in place on a re-run,
never doubled. Entries written for
another --dest are left alone (both run). The file is read, merged, encoded
and checked for writing, and the copy checked, before anything is written,
so a refusal writes nothing. Then the file is written first, by a rename
(a name hard-linked to it keeps the old bytes) after reading it once more
(a file changed meanwhile is left as it is and the run refused), and then
the copy; when the copy fails, the file is put back as it was. Refused: a
destination that is, holds or lies under the file; a file that is not valid
JSON in Cursor's format ({"version": 1, "hooks": {event: [objects]}}),
holds a number or a string it could not write back unchanged, or would grow
past the 1 MB it reads; an entry that runs Perdure's hook with a key this
script does not write; a ~/.cursor or hooks.json that is a link, or is not
a folder or a file; a file or folder that cannot be written. The editor
runs the entries once its window reloads; each running worker only after it
restarts (`pgrep -fl 'worker start --worker-dir'` lists them; stop one and
Grok Build starts a fresh one). This script stops no process.
--no-user-hooks leaves the file as it is. The copy's marker records whether
its installs made the file and which events they made. --uninstall removes
this copy's entries first, an event only when its installs made it and it
is empty, and the file only when they made it and nothing else remains (with
no record, an older install's, only the entries); then it moves the copy out
of the plugin folder, and when that fails, puts the entries back. With
--no-user-hooks it leaves the file alone. A known limit: Grok CLI with
`[features] cursor_hook_entries` on (off by default) runs the file's entries
too and drops additional_context, so there a lesson can be marked delivered
without being seen.

Run it from a Perdure checkout (it needs cursor/), then reload the Cursor
window. Run it again after updating the checkout.

Usage: install-cursor.py [--dest DIR] [--dry-run] [--uninstall] [--no-user-hooks]

Exit codes: 0 done (or nothing to remove) · 1 refused or failed · 2 usage
"""
from __future__ import annotations

import argparse
import datetime
import decimal
import json
import math
import os
import re
import shlex
import shutil
import sys
import tempfile
from pathlib import Path

MARKER = ".perdure-cursor-install.json"
INSTALLED_BY = "scripts/install-cursor.py"
HOOKS_REL = "hooks/cursor-hooks.json"
MANIFEST_REL = ".cursor-plugin/plugin.json"
STAGED_DIR = ".cursor-plugin.pending"    # the new copy's manifest folder until the swap: not a plugin yet
RETIRED_DIR = ".cursor-plugin.retired"   # the old copy's, from just before the swap: no longer a plugin
RULE_REL = "rules/perdure-records.mdc"
RULE_HEAD = ("---\n"
             "description: Keep one Perdure record per task that changes files or decides something, "
             "under perdure/workflows/\n"
             "alwaysApply: true\n"
             "---\n")
# the top-level keys of Cursor's plugin manifest schema (cursor/plugins, schemas/plugin.schema.json,
# additionalProperties false)
MANIFEST_KEYS = {"name", "displayName", "description", "version", "minClientVersions", "author", "publisher",
                 "homepage", "repository", "license", "logo", "keywords", "category", "tags", "commands",
                 "agents", "skills", "rules", "hooks", "variables", "mcpServers"}
TREES = ("skills", "scripts", "templates")
FILES = ("hooks/lessons-delivery.py", "hooks/rot-lint-gate.py", "hooks/pre-compact-archive.py",
         "docs/RECORDS-CONVENTION.md", "LICENSE")
SKIP = {"__pycache__", ".DS_Store"}
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class Refused(Exception):
    """A refusal: printed as one line, exit 1, nothing changed by this run."""


def inside(path, folder) -> bool:
    """True when path is folder or lies under it. Where folder exists, the
    filesystem decides: every existing folder from path up, as written and
    resolved, is compared with it by device and inode, so another spelling
    of the same folder (another case on a case-insensitive disk, a way
    through a link) is caught. Where it does not, resolved, case-normalized
    names decide."""
    try:
        fst = os.stat(folder)
    except OSError:
        p, f = os.path.normcase(os.path.realpath(path)), os.path.normcase(os.path.realpath(folder))
        return p == f or p.startswith(f.rstrip(os.sep) + os.sep)
    for start in (os.path.abspath(path), os.path.realpath(path)):
        cur = start
        while True:
            try:
                st = os.stat(cur)
                if (st.st_dev, st.st_ino) == (fst.st_dev, fst.st_ino):
                    return True
            except OSError:
                pass
            up = os.path.dirname(cur)
            if up == cur:
                break
            cur = up
    return False


def own(src: Path, rel: str) -> Path:
    """src/rel, refused unless it resolves inside the checkout: a tree or a
    file that is a link leading out of it is never copied."""
    path = src / rel
    if not inside(os.path.realpath(path), src):
        raise Refused(f"{rel} resolves outside the checkout: {path} -> {os.path.realpath(path)}")
    return path


def has_marker(folder: Path) -> bool:
    """True when folder holds this script's marker: a regular file (not a
    link) whose JSON names this script and perdure."""
    m = folder / MARKER
    try:
        if m.is_symlink() or not m.is_file():
            return False
        d = json.loads(m.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return False
    return isinstance(d, dict) and d.get("installed-by") == INSTALLED_BY and d.get("plugin") == "perdure"


def on_disk(path: Path) -> Path:
    """path with each part that exists spelled as its folder lists it: on a
    case-insensitive disk another case names the same entry, and the hook
    commands, which the user hooks file is matched by, must carry one
    spelling."""
    out, parts = Path(path.anchor), path.parts[1:]
    for i, name in enumerate(parts):
        try:
            st = os.lstat(out / name)
            names = os.listdir(out)
        except OSError:
            return out.joinpath(*parts[i:])
        if name not in names:
            for n in names:
                try:
                    if n.casefold() == name.casefold() and (os.lstat(out / n).st_dev, os.lstat(out / n).st_ino) \
                            == (st.st_dev, st.st_ino):
                        name = n
                        break
                except OSError:
                    continue
        out = out / name
    return out


def destination(arg, src: Path) -> Path:
    """The destination, checked for shape; raises Refused."""
    if arg is None:
        home = os.environ.get("HOME", "")
        if not home or not os.path.isabs(home) or os.path.realpath(home) == os.sep:
            raise Refused("HOME is not set to a folder; give --dest")
        raw = home
        for part in (".cursor", "plugins", "local", "perdure"):
            raw = os.path.join(raw, part)
            if os.path.islink(raw):   # the default is where Cursor reads, never somewhere a link sends it
                raise Refused(f"{raw} is a link; the default destination must be plain folders (or give --dest)")
    else:
        raw = os.path.expanduser(arg)
    if not raw or not os.path.isabs(raw):
        raise Refused(f"the destination must be an absolute path (got: {arg!r})")
    if any(part in (".", "..") for part in raw.split(os.sep)):
        raise Refused(f"the destination has . or .. segments: {raw}")
    dest = Path(raw.rstrip(os.sep) or os.sep)
    if not NAME_RE.fullmatch(dest.name or ""):
        raise Refused(f"the destination's last folder must be a plain name: {raw}")
    if len(dest.parts) < 4:
        raise Refused(f"the destination is too near the root of the disk: {raw}")
    parent = Path(os.path.realpath(dest.parent))          # /tmp -> /private/tmp and the like
    dest = on_disk(parent / dest.name)                    # another case of an existing folder is that folder
    if len(dest.parts) < 4:                               # the checks hold for the resolved path too
        raise Refused(f"the destination resolves too near the root of the disk: {raw} -> {dest}")
    home = os.path.realpath(os.path.expanduser("~"))
    if inside(home, dest):
        raise Refused(f"the destination is the home folder or holds it: {dest}")
    if inside(dest, src) or inside(src, dest):
        raise Refused(f"the destination is inside this checkout or holds it: {dest}")
    return dest


def check_existing(dest: Path) -> bool:
    """True when dest holds an earlier copy to replace, False when it is
    absent; raises Refused for anything else."""
    if dest.is_symlink():
        raise Refused(f"the destination is a link; not following it: {dest}")
    if not dest.exists():
        return False
    if not dest.is_dir():
        raise Refused(f"the destination exists and is not a folder: {dest}")
    if not has_marker(dest):
        raise Refused(f"the destination exists and was not installed by this script (no {MARKER}): {dest}")
    return True


def remove_tree(path: Path, parent: Path, prefix: str = "", marked: bool = True) -> None:
    """Remove a folder this script made: an installed copy, or with `prefix`
    one of its temporary folders beside it. Checked first: an absolute path
    directly in `parent`, at least three folders deep, not a link, a folder,
    its name starting with `prefix`, and (marked) carrying the marker. Only
    this run's own new folder, which may fail before the marker is in, is
    removed unmarked."""
    s = str(path)
    if not s or not path.is_absolute() or path.parent != parent or len(path.parts) < 4 \
            or not path.name or path.is_symlink() or not path.is_dir():
        raise Refused(f"refusing to remove an unexpected path: {s!r}")
    if prefix and not path.name.startswith(prefix):
        raise Refused(f"refusing to remove a folder this script did not make: {s}")
    if marked and not has_marker(path):
        raise Refused(f"refusing to remove a folder without {MARKER}: {s}")
    shutil.rmtree(path)


def leftovers(dest: Path) -> list:
    """Temporary folders an earlier run left beside dest (killed mid-build or
    mid-swap): .<name>.new-* and .<name>.old-* that carry the marker."""
    found = []
    try:
        names = sorted(os.listdir(dest.parent))
    except OSError:
        return found
    for n in names:
        if n.startswith((f".{dest.name}.new-", f".{dest.name}.old-")):
            f = dest.parent / n
            if not f.is_symlink() and f.is_dir() and has_marker(f):
                found.append(f)
    return found


def sweep(dest: Path, dry: bool) -> None:
    for f in leftovers(dest):
        if dry:
            print(f"  would remove a folder an earlier run left: {f}")
            continue
        try:
            remove_tree(f, dest.parent, prefix=f".{dest.name}.")
            print(f"  removed a folder an earlier run left: {f}")
        except (Refused, OSError) as e:
            print(f"install-cursor.py: warning: could not remove {f}: {e}", file=sys.stderr)


def add_tree(files: dict, folder: Path, rel: str, src: Path, depth: int = 0) -> None:
    """Every file under folder, by its path in the copy. A link is followed
    (materialized) only when it resolves inside the checkout."""
    if depth > 16:
        raise Refused(f"folders nested too deep (a link cycle?): {folder}")
    for entry in sorted(os.scandir(folder), key=lambda e: e.name):
        if entry.name in SKIP or entry.name.endswith((".pyc", ".pyo")):
            continue
        p = Path(entry.path)
        target = p
        if entry.is_symlink():
            target = Path(os.path.realpath(p))
            if not inside(target, src) or not target.exists():
                raise Refused(f"a link leaves the checkout or leads nowhere: {p} -> {os.readlink(p)}")
        r = f"{rel}/{entry.name}"
        if target.is_dir():
            add_tree(files, target, r, src, depth + 1)
        elif target.is_file():
            files[r] = target


def plan(src: Path, dest: Path, record=None):
    """(files, version): every path of the copy mapped to its source file or
    its generated bytes, and the version installed; record, what the installs
    at dest made in the user hooks file, goes into the marker. Raises Refused
    when the checkout is not one this script can install from."""
    try:
        manifest_bytes = own(src, "cursor/plugin.json").read_bytes()
        hooks_bytes = own(src, "cursor/hooks.json").read_bytes()
        manifest, hooks = json.loads(manifest_bytes), json.loads(hooks_bytes)
        claude = json.loads(own(src, ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        template = own(src, "templates/AGENTS.user.md").read_text(encoding="utf-8")
    except (OSError, ValueError) as e:
        raise Refused(f"run this from a Perdure checkout with cursor/ in it ({e.__class__.__name__}: {e})")
    if not isinstance(manifest, dict) or not set(manifest) <= MANIFEST_KEYS or manifest.get("name") != "perdure":
        raise Refused("cursor/plugin.json is not a Cursor manifest for perdure (unknown keys, or another name)")
    version = manifest.get("version")
    if not isinstance(version, str) or version != claude.get("version"):
        raise Refused(f"cursor/plugin.json's version {version!r} differs from .claude-plugin/plugin.json's "
                      f"{claude.get('version')!r}")
    if manifest.get("hooks") != "./" + HOOKS_REL:
        raise Refused(f"cursor/plugin.json must name ./{HOOKS_REL} as its hooks")
    if not isinstance(hooks, dict) or hooks.get("version") != 1 or not isinstance(hooks.get("hooks"), dict):
        raise Refused("cursor/hooks.json is not in Cursor's format ({\"version\": 1, \"hooks\": {...}})")
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    marker = {"installed-by": INSTALLED_BY, "plugin": "perdure", "version": version, "installed": stamp}
    if record is not None:
        marker["user-hooks"] = record
    files = {MARKER: (json.dumps(marker, indent=2) + "\n").encode("utf-8")}   # first: a leftover can be swept
    for t in TREES:
        if not own(src, t).is_dir():
            raise Refused(f"missing in the checkout: {t}/")
        add_tree(files, src / t, t, src)
    for f in FILES:
        if not own(src, f).is_file():
            raise Refused(f"missing in the checkout: {f}")
        files[f] = src / f
    files[HOOKS_REL] = anchored_hooks(hooks, dest, files)
    files[RULE_REL] = (RULE_HEAD + template).encode("utf-8")
    files[MANIFEST_REL] = manifest_bytes          # staged under STAGED_DIR until the copy is in place
    return files, version


UNSAFE_IN_COMMAND = re.compile(r'["$`\\\n\r%!]')   # % and ! as cmd.exe expands them, even in quotes


def anchored_hooks(hooks: dict, dest: Path, files: dict) -> bytes:
    """cursor/hooks.json with each `<interpreter> hooks/<script> <args>` command
    rewritten to the installed copy's absolute script path, quoted; the
    interpreter stays as cursor/hooks.json names it. The path is written with
    forward slashes, which Windows and Python accept and no shell rewrites
    inside double quotes. Raises Refused on any other command shape, and on a
    destination whose path a double-quoted command could not carry as is."""
    root = str(dest)
    for sep in (os.sep, os.altsep):
        if sep and sep != "/":
            root = root.replace(sep, "/")
    if UNSAFE_IN_COMMAND.search(root):
        raise Refused(f"the destination's path holds a character a hook command cannot quote: {root!r}")
    out = dict(hooks)                                  # every top-level field kept; only commands change
    out["hooks"] = {}
    for event, entries in hooks["hooks"].items():
        if not isinstance(entries, list):
            raise Refused(f"cursor/hooks.json: {event} is not a list")
        new = []
        for entry in entries:
            cmd = entry.get("command") if isinstance(entry, dict) else None
            try:
                parts = shlex.split(cmd) if isinstance(cmd, str) else []
            except ValueError:
                parts = []
            if len(parts) < 2 or not re.fullmatch(r"[A-Za-z0-9_.-]+", parts[0]) or not re.fullmatch(r"hooks/[A-Za-z0-9_.-]+\.py", parts[1]) \
                    or any(UNSAFE_IN_COMMAND.search(a) or not re.fullmatch(r"[A-Za-z0-9_.=-]+", a) for a in parts[2:]):
                raise Refused(f"cursor/hooks.json: a command this script cannot anchor: {cmd!r}")
            if parts[1] not in files:
                raise Refused(f"cursor/hooks.json: {parts[1]} is not in the copy")
            e = dict(entry)
            e["command"] = " ".join([parts[0], '"' + root + "/" + parts[1] + '"'] + parts[2:])
            new.append(e)
        out["hooks"][event] = new
    return (json.dumps(out, indent=2) + "\n").encode("utf-8")


def summary(files: dict) -> str:
    skills = sorted({k.split("/")[1] for k in files if k.startswith("skills/") and k.endswith("/SKILL.md")})
    scripts = [k for k in files if k.startswith("scripts/") and k.count("/") == 1]
    return (f"{len(files)} files: {len(skills)} skills, scripts/ ({len(scripts)} files), the hooks (lessons, record "
            f"lint, archive before compacting) and {HOOKS_REL}, the records rule ({RULE_REL}), templates/, docs/RECORDS-CONVENTION.md, LICENSE, "
            f".cursor-plugin/plugin.json and the marker")


def build(files: dict, tmp: Path) -> None:
    """Write the copy into tmp, the marker first, the manifest under
    STAGED_DIR, so the folder is never a loadable plugin before the swap."""
    for rel, what in files.items():
        if rel == MANIFEST_REL:
            rel = STAGED_DIR + "/plugin.json"
        out = tmp / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(what, bytes):
            out.write_bytes(what)
            os.chmod(out, 0o644)
        else:
            shutil.copy2(what, out)


def install(src: Path, dest: Path, dry: bool, planned=None) -> int:
    """Build beside dest, then swap: the old copy's manifest folder is
    retired first, the old copy moved aside, the new one renamed in, and
    only then its manifest folder named .cursor-plugin. A run killed at any
    step leaves at most one loadable plugin, and the next run sweeps what
    it left. Exit 0 with a warning when the new copy is in and the old one
    could not be removed."""
    files, version = planned or plan(src, dest)
    replacing = check_existing(dest)
    parent = dest.parent
    if dry:
        print(f"install-cursor.py: dry run, nothing written. Would install Perdure {version} for Cursor at {dest}"
              + (", replacing the copy installed there before." if replacing else "."))
        sweep(dest, dry=True)
        print("  " + summary(files))
        return 0
    made, p = [], parent                                          # folders this run makes, deepest first
    while not os.path.lexists(p) and p.parent != p:
        made.append(p)
        p = p.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
        sweep(dest, dry=False)
        old = swap(files, dest, replacing)
    except BaseException:
        for d in made:                                            # a failed build leaves no empty folder it made
            try:
                os.rmdir(d)
            except OSError:
                break
        raise
    print(f"install-cursor.py: installed Perdure {version} for Cursor at {dest}")
    if replacing:
        print("  replaced the copy installed there before")
    print("  " + summary(files))
    if old is not None:
        try:
            remove_tree(old, parent, prefix=f".{dest.name}.old-")
        except (Refused, OSError) as e:
            print(f"install-cursor.py: warning: the new copy is in place, but the old one is left at {old} "
                  f"({e}); the next run removes it", file=sys.stderr)
    print("  next: reload the Cursor window (or the Grok Build app) so it loads the plugin; "
          "a chat already open keeps what it started with")
    return 0


def swap(files: dict, dest: Path, replacing: bool):
    """Build the copy beside dest and swap it in (see install); returns where the old copy went, or None."""
    parent = dest.parent
    prefix = f".{dest.name}.new-"
    tmp = Path(tempfile.mkdtemp(prefix=prefix, dir=str(parent)))
    old = None
    try:
        os.chmod(tmp, 0o755)                                      # mkdtemp's 0700, as a plugin folder would not be
        build(files, tmp)
        retired = False
        if replacing:
            live = dest / ".cursor-plugin"
            if live.is_dir() and not live.is_symlink():
                os.rename(live, dest / RETIRED_DIR)               # the old copy stops being a plugin first
                retired = True
            old = parent / f".{dest.name}.old-{os.urandom(4).hex()}"
            os.rename(dest, old)
        try:
            os.rename(tmp, dest)
        except OSError:
            if old is not None:
                os.rename(old, dest)
                if retired:
                    os.rename(dest / RETIRED_DIR, dest / ".cursor-plugin")
                old = None
            raise
        os.rename(dest / STAGED_DIR, dest / ".cursor-plugin")     # now, and only now, a plugin
    except BaseException:
        if tmp.exists():
            remove_tree(tmp, parent, prefix=prefix, marked=False)
        raise
    return old


def retire(dest: Path) -> Path:
    """Move the copy at dest out of the plugin folder, its manifest folder renamed first so it stops being a
    plugin; a failure at either rename puts back what was moved and raises. Returns where the copy went."""
    live, retired = dest / ".cursor-plugin", dest / RETIRED_DIR
    moved = False
    if live.is_dir() and not live.is_symlink():
        os.rename(live, retired)
        moved = True
    old = dest.parent / f".{dest.name}.old-{os.urandom(4).hex()}"
    try:
        os.rename(dest, old)
    except BaseException:
        if moved:
            try:
                os.rename(retired, live)
            except OSError:
                pass
        raise
    return old


def uninstall(dest: Path, dry: bool, change=None) -> int:
    """Remove Perdure's entries from the user hooks file (with change), then the copy at dest: everything
    checked before anything is written; the entries go first, so none is left running a removed hook, and
    when the copy cannot then be moved out of the plugin folder the entries are put back."""
    if dest.is_symlink():
        raise Refused(f"the destination is a link; not following it: {dest}")
    present = dest.exists()
    if present:
        check_existing(dest)
        if not dry:
            writable(dest.parent, f"the plugin copy at {dest}")
    undo = None
    if change is not None:
        undo = apply_user(change, dry, remove=True)
    if not present:
        print(f"install-cursor.py: nothing installed at {dest}")
        sweep(dest, dry)
    elif dry:
        print(f"install-cursor.py: dry run, nothing removed. Would remove the copy at {dest}")
        sweep(dest, dry=True)
    else:
        sweep(dest, dry=False)
        try:
            old = retire(dest)
        except BaseException:
            restore_user(undo)
            raise
        try:
            remove_tree(old, dest.parent, prefix=f".{dest.name}.old-")
            print(f"install-cursor.py: removed the copy at {dest}; reload the Cursor window")
        except (Refused, OSError) as e:
            print(f"install-cursor.py: warning: the copy is out of the plugin folder, no longer loadable, but left at "
                  f"{old} ({e}); the next run removes it", file=sys.stderr)
    if change is None:
        print("  ~/.cursor/hooks.json left as it is (--no-user-hooks); any of Perdure's entries there now run a hook "
              "that is gone")
    elif not dry and change["action"] != "none":
        worker_note(removed=True)
    return 0


# ---------------------------------------------------------------- the user hooks file: ~/.cursor/hooks.json

HOOKS_MAX = 1 << 20     # bytes: a larger user hooks file is refused, not read, and never written
BARE_NAME = re.compile(r"[A-Za-z0-9_.-]+")
PYTHON_NAME = re.compile(r"(?:python[0-9.]*|py)(?:\.exe)?", re.I)
PLAIN_ARG = re.compile(r"[A-Za-z0-9_.=-]+")       # the arguments anchored_hooks writes
SHELL_CHARS = re.compile(r"[`$\n\r]")


def user_file(required: bool = True):
    """The user hooks file, $HOME/.cursor/hooks.json. HOME is the trust root: resolved once, and only the
    links below it are refused. Raises Refused when HOME is not a folder, or returns None (not required)."""
    home = os.environ.get("HOME", "")
    if not home or not os.path.isabs(home) or not os.path.isdir(home) or os.path.realpath(home) == os.sep:
        if required:
            raise Refused("HOME is not set to a folder; give --no-user-hooks to install the copy only")
        return None
    return Path(os.path.realpath(home)) / ".cursor" / "hooks.json"


def overlapping(dest: Path, f: Path) -> bool:
    """True when dest is f, holds it or lies under it: by the filesystem where they exist, and by their
    names compared without case, which refuses more than it must on a case-sensitive disk."""
    if inside(dest, f) or inside(f, dest):
        return True
    a, b = os.path.normcase(str(dest)).casefold(), os.path.normcase(str(f)).casefold()
    return a == b or a.startswith(b.rstrip(os.sep) + os.sep) or b.startswith(a.rstrip(os.sep) + os.sep)


def same(a, b) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def read_record(dest: Path):
    """What the installs at dest made in a user hooks file, from the marker of the copy there:
    {"file", "created-file", "created-events"}; None when there is no marked copy or no valid record (an
    install older than the record)."""
    if dest.is_symlink() or not has_marker(dest):
        return None
    try:
        rec = json.loads((dest / MARKER).read_text(encoding="utf-8")).get("user-hooks")
    except (OSError, ValueError, RecursionError, AttributeError):
        return None
    if not isinstance(rec, dict) or not isinstance(rec.get("file"), str) or type(rec.get("created-file")) is not bool \
            or not isinstance(rec.get("created-events"), list) \
            or not all(isinstance(e, str) for e in rec["created-events"]):
        return None
    return rec


def record_for(rec, f: Path):
    """rec when it is about the user hooks file f, else None."""
    return rec if rec is not None and (rec["file"] == str(f) or same(rec["file"], f)) else None


def made_record(c: dict, rec) -> dict:
    """The marker's record after this install: the file made when there was none, the events made when they
    were missing, joined with what the earlier installs at the destination made (rec)."""
    if c["before"] is None:
        return {"file": str(c["file"]), "created-file": True, "created-events": sorted(c["events"])}
    rec = rec or {}
    return {"file": str(c["file"]), "created-file": bool(rec.get("created-file")),
            "created-events": sorted(set(rec.get("created-events", ())) | set(c["new-events"]))}


def hook_entries(src: Path, dest: Path) -> dict:
    """Perdure's entries for the user hooks file, by event: cursor/hooks.json anchored at dest, as the copy's
    hooks/cursor-hooks.json is, so both run the same commands."""
    try:
        hooks = json.loads(own(src, "cursor/hooks.json").read_bytes())
    except (OSError, ValueError) as e:
        raise Refused(f"run this from a Perdure checkout with cursor/ in it ({e.__class__.__name__}: {e})")
    if not isinstance(hooks, dict) or hooks.get("version") != 1 or not isinstance(hooks.get("hooks"), dict):
        raise Refused("cursor/hooks.json is not in Cursor's format ({\"version\": 1, \"hooks\": {...}})")
    return json.loads(anchored_hooks(hooks, dest, dict.fromkeys(FILES)))["hooks"]


def scripts_of(entries: dict) -> set:
    """The absolute script paths Perdure's entries run (each command's second word)."""
    return {shlex.split(e["command"])[1] for xs in entries.values() for e in xs}


def invocation(cmd: str):
    """The words of cmd when it is one plain invocation, else None: no backtick, $, newline or carriage
    return, and no shell operator (&&, ||, ;, |, >, >>, <, &, parentheses) outside quotes. A "#" stays in
    its word (no comment stripping), so the plain-argument check refuses it."""
    if SHELL_CHARS.search(cmd):
        return None
    try:
        lx = shlex.shlex(cmd, posix=True, punctuation_chars=True)
        lx.commenters = ""            # shlex drops "#..." by default; sh does not, mid-word: keep it in the word
        lx.whitespace_split = True
        words = list(lx)
    except ValueError:
        return None
    if any(w and not w.strip(lx.punctuation_chars) for w in words):
        return None
    return words


def perdure_entry(event: str, entry, entries: dict) -> bool:
    """True for one of Perdure's entries. Cursor's hooks format has no field for a marker, so an entry is
    Perdure's only in one of Perdure's events, and only when its command is one plain invocation of this
    destination's hook: a bare interpreter name (a Python one, or the one cursor/hooks.json names), exactly
    the hook's path, then arguments of the shape anchored_hooks writes (an older build's too). An entry
    that adds shell syntax, merely names the hook, or runs it by an interpreter's path is someone else's,
    kept as it is; so are the entries of an install with another --dest."""
    ours = entries.get(event)
    cmd = entry.get("command") if isinstance(entry, dict) else None
    if not ours or not isinstance(cmd, str):
        return False
    parts = invocation(cmd)
    if not parts or len(parts) < 2 or not BARE_NAME.fullmatch(parts[0]) \
            or not all(PLAIN_ARG.fullmatch(a) for a in parts[2:]):
        return False
    words = [shlex.split(e["command"]) for e in ours]
    return (parts[0] in {w[0] for w in words} or PYTHON_NAME.fullmatch(parts[0]) is not None) \
        and parts[1] in {w[1] for w in words}


def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError(f"the key {k!r} appears twice")
        d[k] = v
    return d


def _constant(name):
    raise ValueError(f"{name} is not JSON")


def _float(text):
    """A JSON number with a fraction or an exponent, refused when writing it back would change its value:
    out of a double's range (1e999 is not Infinity) or with more digits than a double keeps."""
    f = float(text)
    if not math.isfinite(f) or decimal.Decimal(text) != decimal.Decimal(repr(f)):
        raise ValueError(f"the number {text[:40]} would change if written back")
    return f


def hooks_shape(doc) -> str:
    """'' for Cursor's hooks format, else what is wrong."""
    if not isinstance(doc, dict):
        return "not a JSON object"
    if type(doc.get("version")) is not int or doc["version"] != 1:
        return "a version other than 1"
    if not isinstance(doc.get("hooks"), dict):
        return "no hooks object"
    for event, xs in doc["hooks"].items():
        if not isinstance(xs, list) or not all(isinstance(x, dict) for x in xs):
            return f"hooks.{event} is not a list of objects"
    return ""


def read_hooks_file(f: Path):
    """(doc, mode, bytes) of the user hooks file, or (None, None, None) when there is none; raises Refused
    for a link, something not a file, a file too large, invalid JSON (duplicate keys, NaN, Infinity, a
    number a rewrite would change, a byte order mark included) or another shape than Cursor's."""
    if f.is_symlink():
        raise Refused(f"{f} is a link; not following it")
    if not f.exists():
        return None, None, None
    if not f.is_file():
        raise Refused(f"{f} is not a file")
    st = f.stat()
    if st.st_size > HOOKS_MAX:
        raise Refused(f"{f} is larger than {HOOKS_MAX} bytes")
    try:
        raw = f.read_bytes()
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant, parse_float=_float)
    except (OSError, UnicodeDecodeError, ValueError, RecursionError, decimal.DecimalException) as e:
        raise Refused(f"{f} is not valid JSON this script can keep as it is ({e}); fix or move it, then run "
                      f"this again")
    why = hooks_shape(doc)
    if why:
        raise Refused(f"{f} is not in Cursor's hooks format ({why}); fix or move it, then run this again")
    return doc, st.st_mode & 0o7777, raw


def merged(doc, entries: dict) -> dict:
    """doc with Perdure's entries in place: in each of Perdure's events the first Perdure entry is replaced
    by them (or they are appended) and any other is dropped; every other entry, event and top-level field
    stays as it was, in its order."""
    if doc is None:
        return {"version": 1, "hooks": {e: list(xs) for e, xs in entries.items()}}
    hooks = {}
    for event, xs in doc["hooks"].items():
        if event not in entries:
            hooks[event] = xs
            continue
        new, placed = [], False
        for x in xs:
            if not perdure_entry(event, x, entries):
                new.append(x)
            elif not placed:
                new.extend(entries[event])
                placed = True
        if not placed:
            new.extend(entries[event])
        hooks[event] = new
    for event, xs in entries.items():
        if event not in hooks:
            hooks[event] = list(xs)
    out = dict(doc)
    out["hooks"] = hooks
    return out


def unmerged(doc: dict, entries: dict, made: set) -> dict:
    """doc without Perdure's entries; an event goes only when an install at this destination made it (made)
    and it is empty now."""
    hooks = {}
    for event, xs in doc["hooks"].items():
        new = [x for x in xs if not perdure_entry(event, x, entries)]
        if new or event not in made:
            hooks[event] = new
    out = dict(doc)
    out["hooks"] = hooks
    return out


def encoded(doc: dict) -> bytes:
    """The bytes a hooks file is written with; raises Refused when doc cannot be written back as it is (a
    lone surrogate cannot be UTF-8; a non-finite number is not JSON) or would be larger than this script
    reads back."""
    try:
        data = (json.dumps(doc, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    except (UnicodeEncodeError, ValueError) as e:
        raise Refused(f"cannot write the merged file back as UTF-8 JSON ({e.__class__.__name__}: {e})")
    if len(data) > HOOKS_MAX:
        raise Refused(f"the merged user hooks file would be {len(data)} bytes, more than the {HOOKS_MAX} this "
                      f"script reads back; not writing it")
    return data


def writable(path: Path, what: str, folder: bool = False) -> None:
    """Refused unless path (an existing file) or the nearest existing folder at or above it can be written.
    folder: path is a folder to write in, so the nearest existing path at or above it must be a folder (a
    file there passed, and the install failed at mkdir after writing the user hooks file; Gemini, 2026-12-23)."""
    p = path
    while not os.path.lexists(p) and p.parent != p:
        p = p.parent
    if folder and not os.path.isdir(p):
        raise Refused(f"cannot write {what}: {p} is not a folder")
    if os.path.isdir(p):
        ok = os.access(p, os.W_OK | os.X_OK)
    else:
        ok = os.access(p, os.W_OK) and os.access(p.parent, os.W_OK | os.X_OK)
    if not ok:
        raise Refused(f"cannot write {what}: {p} is not writable")


def user_change(f: Path, entries: dict, remove: bool, rec=None) -> dict:
    """What the run does to the user hooks file, worked out and encoded before anything is written; rec is
    what the installs at the destination made there (None: remove the entries only). Raises Refused."""
    cdir = f.parent
    if cdir.is_symlink():
        raise Refused(f"{cdir} is a link; not following it")
    if cdir.exists() and not cdir.is_dir():
        raise Refused(f"{cdir} is not a folder")
    doc, mode, raw = read_hooks_file(f)
    for event, xs in (doc or {}).get("hooks", {}).items():
        known = {k for e in entries.get(event, ()) for k in e}
        for x in xs:
            extra = sorted(set(x) - known) if perdure_entry(event, x, entries) else []
            if extra:                    # replacing or removing the entry would lose them
                raise Refused(f"{f}: an entry in {event} runs Perdure's hook but also carries "
                              f"{', '.join(map(repr, extra))[:200]}, which this script does not write; move "
                              f"that to an entry of its own, then run this again")
    mine = [perdure_entry(e, x, entries) for e, xs in (doc or {}).get("hooks", {}).items() for x in xs]
    c = {"file": f, "mode": mode if mode is not None else 0o644, "before": raw, "data": None,
         "events": list(entries), "new-events": [e for e in entries if doc is None or e not in doc["hooks"]],
         "scripts": scripts_of(entries), "had": sum(mine), "kept": len(mine) - sum(mine)}
    if remove:
        new = unmerged(doc, entries, set(rec["created-events"]) if rec else set()) if doc is not None else None
        if new == doc:
            c["action"] = "none"
        elif rec and rec["created-file"] and not new["hooks"] and set(new) <= {"version", "hooks"}:
            c["action"] = "delete"
        else:
            c["action"], c["data"] = "write", encoded(new)
    else:
        new = merged(doc, entries)
        c["action"] = "none" if new == doc else "write"
        if c["action"] == "write":
            c["data"] = encoded(new)
    if c["action"] != "none":
        writable(f, f"{f}")
    return c


def contents(f: Path):
    """f's bytes; None when there is no file; something no read gives when it is not a plain file."""
    if not os.path.lexists(f):
        return None
    if f.is_symlink() or not f.is_file():
        return b"\0not a plain file"
    return f.read_bytes()


def changed(f: Path) -> Refused:
    return Refused(f"{f} changed while this run worked on it; left as it is now, run this again")


def discard(tmp: str) -> None:
    """Remove a temporary file this run made; when it cannot be removed, name it."""
    try:
        os.unlink(tmp)
    except OSError as e:
        print(f"install-cursor.py: warning: could not remove the temporary file {tmp} ({e}); remove it by hand",
              file=sys.stderr)


_ANY = object()


def write_atomic(f: Path, data: bytes, mode: int, expect=_ANY) -> bool:
    """data to f by a rename from a temporary file beside it: never half written, and a name hard-linked to
    the old file keeps the old bytes. With expect (the bytes f held when the run read it, None for no
    file), f is read again just before the rename and left alone when it changed. On any failure the
    temporary file goes, and the folder too when this call made it. Returns whether it made the folder."""
    made = not os.path.lexists(f.parent)
    f.parent.mkdir(exist_ok=True)
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(prefix=f".{f.name}.perdure-", dir=str(f.parent))
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.chmod(tmp, mode)
        if expect is not _ANY and contents(f) != expect:
            raise changed(f)
        os.replace(tmp, f)
    except BaseException:
        if tmp is not None:
            discard(tmp)
        if made:
            try:
                os.rmdir(f.parent)
            except OSError:
                pass
        raise
    return made


def apply_user(c: dict, dry: bool, remove: bool):
    """Write the user hooks file's change; returns what restore_user needs to put it back (None when
    nothing was written)."""
    f = c["file"]
    head = "install-cursor.py: dry run, nothing written. " if dry else "install-cursor.py: "
    if c["action"] == "none":
        print(f"{head}{f}: " + ("no Perdure entries for this copy; nothing to remove" if remove
                                 else "Perdure's entries already in place; unchanged"))
        return None
    undo = None
    if not dry:
        if c["action"] == "delete":
            if contents(f) != c["before"]:
                raise changed(f)
            f.unlink()
            undo = {"file": f, "before": c["before"], "mode": c["mode"], "wrote": None, "made-dir": False}
        else:
            made = write_atomic(f, c["data"], c["mode"], expect=c["before"])
            undo = {"file": f, "before": c["before"], "mode": c["mode"], "wrote": c["data"], "made-dir": made}
    if remove:
        gone = (f" and the file, which {'holds' if dry else 'held'} nothing else" if c["action"] == "delete"
                else f"; {c['kept']} other entries kept")
        print(f"{head}{f}: {'would remove' if dry else 'removed'} Perdure's {c['had']} entries{gone}")
        return undo
    verb = ("replace" if c["had"] else "add") if dry else ("replaced" if c["had"] else "added")
    print(f"{head}{f}: {'would ' if dry else ''}{verb} Perdure's entries ({', '.join(c['events'])}), which run "
          f"{', '.join(sorted(c['scripts']))}; {c['kept']} other entries kept")
    return undo


def restore_user(u) -> None:
    """Put the user hooks file back as this run found it, after a later step failed: its old bytes, or no
    file (and no ~/.cursor) when this run made them. Left alone, with a warning, when it changed since."""
    if not u:
        return
    f = u["file"]
    try:
        if u["before"] is None:
            if contents(f) != u["wrote"]:
                raise changed(f)
            f.unlink()
            if u["made-dir"]:
                try:
                    os.rmdir(f.parent)
                except OSError:
                    pass
        else:
            write_atomic(f, u["before"], u["mode"], expect=u["wrote"])
        print(f"install-cursor.py: {f} put back as it was", file=sys.stderr)
    except (Refused, OSError) as e:
        print(f"install-cursor.py: warning: could not put {f} back as it was ({e}); check Perdure's entries "
              f"there", file=sys.stderr)


def worker_note(removed: bool = False) -> None:
    """When a change to the user hooks file takes effect. The script never stops a process itself."""
    if removed:
        head = ("  the editor's agent stops running the removed entries when its window reloads; each running Grok "
                "Build worker keeps them until it restarts")
    else:
        head = ("  the editor's agent runs the user hooks once its window reloads; each running Grok Build worker "
                "(one per repository, for Project chats) runs them only after it restarts")
    print(head + ": `pgrep -fl 'worker start --worker-dir'` lists them; stop one and Grok Build starts a fresh one. "
          "This script stops no process")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Install Perdure as a Cursor plugin (Cursor, and the Grok Build desktop app): a "
                    "self-contained copy with the skills, the records rule and the hooks (lessons, record lint, "
                    "archive before compacting), whose "
                    "entries also go into the user hooks file, ~/.cursor/hooks.json.")
    ap.add_argument("--dest", help="the plugin folder to write (default: ~/.cursor/plugins/local/perdure); "
                                   "an existing one must carry this script's marker")
    ap.add_argument("--dry-run", action="store_true", help="say what would happen; write nothing")
    ap.add_argument("--uninstall", action="store_true",
                    help="remove the copy this script installed and its entries in ~/.cursor/hooks.json, and "
                         "the events and the file when its installs made them and nothing else is left in them")
    ap.add_argument("--no-user-hooks", action="store_true",
                    help="leave ~/.cursor/hooks.json as it is; install or remove the copy only. By default "
                         "Perdure's hook entries go there too, for Grok Build's Project chats, whose worker runs "
                         "that file and no plugin's hooks: other entries are kept, and each running worker runs "
                         "them only after it restarts")
    args = ap.parse_args()
    src = Path(__file__).resolve().parent.parent
    try:
        dest = destination(args.dest, src)
        f = user_file(required=not args.no_user_hooks)
        if f is not None and overlapping(dest, f):
            raise Refused(f"the destination {dest} is, holds or lies under the user hooks file {f}")
        rec = read_record(dest)
        change = None if args.no_user_hooks else \
            user_change(f, hook_entries(src, dest), args.uninstall, record_for(rec, f))
        if args.uninstall:
            return uninstall(dest, args.dry_run, change)
        planned = plan(src, dest, rec if change is None else made_record(change, record_for(rec, f)))
        check_existing(dest)
        writable(dest.parent, f"the plugin copy at {dest}", folder=True)
        undo = apply_user(change, args.dry_run, remove=False) if change is not None else None
        try:
            install(src, dest, args.dry_run, planned)        # the user file first: a failure here puts it back
        except BaseException:
            restore_user(undo)
            raise
        if change is None:
            print("  ~/.cursor/hooks.json left as it is (--no-user-hooks): unless Perdure's entries are already there, "
                  "Grok Build's Project chats get no lessons by hook")
        elif not args.dry_run:
            worker_note()
        return 0
    except Refused as e:
        print(f"install-cursor.py: refused: {e}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"install-cursor.py: failed: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
