#!/usr/bin/env python3
"""Install complete packages, with a read-only plan and per-host rollback."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from dataclasses import dataclass
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import sys
import tempfile
from urllib.parse import unquote

REPO = Path(__file__).resolve().parents[1]
HOME = Path.home().resolve()
STATE = HOME / ".local/state/wujs-curated-skills"
RECEIPT = STATE / "installed.json"
AGY = HOME / ".gemini/config/skills.json"
AGY_MAX_BYTES = 1_000_000  # T3 Code's per-manifest discovery limit.
CLIENT_DIRS = {".agents", ".cursor", ".claude", ".codex"}
BRIDGE = "wujs-curated-skills.mdc"
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_json(path):
    require(not path.is_symlink(), f"unexpected symlink: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    tmp = path.with_name("." + path.name + "-" + secrets.token_hex(6))
    stream = tmp.open("x", encoding="utf-8")
    try:
        with stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def check_parents(directory):
    for path in (directory, *directory.parents):
        require(not path.is_symlink(), f"directory is a symlink: {path}")
        require(not path.exists() or path.is_dir(), f"expected a directory: {path}")


def names(entries):
    require(isinstance(entries, list) and all(isinstance(n, str) and NAME.fullmatch(n)
                                              for n in entries), "invalid package names")
    require(len(set(entries)) == len(entries), "duplicate package names")
    return set(entries)


def package_paths(repo, data):
    packages = {}
    for entry in data["skills"]:
        path = Path(entry)
        parts = path.parts
        require(len(parts) == 3 and parts[0] == "skills" and all(NAME.fullmatch(s) for s in parts),
                f"invalid manifest entry: {entry}")
        src = repo / path
        check_parents(src)
        require((src / "SKILL.md").is_file() and src.name not in packages,
                f"missing SKILL.md or duplicate skill: {entry}")
        packages[src.name] = src
    return packages


def catalog(profile):
    data = read_json(REPO / "manifest.json")
    packages = package_paths(REPO, data)
    all_names = set(packages)
    retired = names(data.get("deprecated_skill_names", []))
    require(all_names and not retired & all_names, "empty catalog or active skill marked deprecated")
    chosen = all_names
    if profile:
        profiles = data["profiles"]
        require(profile in profiles, f"unknown profile: {profile}")
        spec = profiles[profile]
        require(isinstance(spec, dict) and set(spec) in ({"include"}, {"exclude"}),
                f"invalid profile: {profile}")
        group = names(next(iter(spec.values())))
        require(group <= all_names, f"unknown skills in {profile}: {sorted(group - all_names)}")
        chosen = group if "include" in spec else all_names - group
        require(chosen, f"empty profile: {profile}")
    selected = {n: p for n, p in packages.items() if n in chosen}
    for src in selected.values():
        # Check the flattened layout, including links in nested references.
        for doc in src.rglob("*.md"):
            require(not doc.is_symlink(), f"unexpected symlink: {doc}")
            body = re.sub(r"\x60{3}.*?\x60{3}", "", doc.read_text(encoding="utf-8"), flags=re.S)
            for target in re.findall(r"\]\(([^\s)]+)\)", body):
                link = unquote(target.split("#", 1)[0])
                if not link or "://" in link or link.startswith(("/", "mailto:")):
                    continue
                flat = Path(os.path.normpath(doc.relative_to(src.parent).parent / link))
                owner = selected.get(flat.parts[0]) if flat.parts else None
                require(owner and owner.joinpath(*flat.parts[1:]).is_file(),
                        f"missing installed reference in {src.name}: {target}")
        body = (src / "SKILL.md").read_text(encoding="utf-8")
        mentioned = set(re.findall(r"\x60([a-z0-9-]+)\x60", body)) & all_names
        require(mentioned <= chosen, f"{src.name} refers to excluded skills: {sorted(mentioned - chosen)}")
    return selected, sorted(retired)


def hash_rows(rows):
    content, exact = hashlib.sha256(), hashlib.sha256()
    for name, mode, data in rows:
        fields = [name, stat.S_IFMT(mode)]
        if data is not None:
            fields.append(hashlib.sha256(data).hexdigest())
        content.update(json.dumps(fields).encode() + b"\n")
        exact.update(json.dumps([*fields, stat.S_IMODE(mode)]).encode() + b"\n")
    return content.hexdigest(), exact.hexdigest()


def fingerprints(path):
    """Read content once, pairing the ownership check with the exact backup check."""
    if path.is_symlink():
        target = "link:" + os.readlink(path)
        return target, target
    if not path.exists():
        return None, None

    def rows():
        items = [path, *sorted(path.rglob("*"))] if path.is_dir() else [path]
        for item in items:
            mode = item.lstat().st_mode
            require(stat.S_ISDIR(mode) or stat.S_ISREG(mode), f"unsafe package entry: {item}")
            yield str(item.relative_to(path)), mode, item.read_bytes() if stat.S_ISREG(mode) else None

    return hash_rows(rows())


def digest(path, *, exact=False):
    return fingerprints(path)[int(exact)]


def copy_node(src, dst):
    if src.is_symlink():
        dst.symlink_to(os.readlink(src))
    elif src.is_dir():
        shutil.copytree(src, dst, symlinks=True)
    else:
        shutil.copy2(src, dst, follow_symlinks=False)


def preserve_modes(current, staged):
    if current.is_symlink() or not current.exists():
        return
    for node in [staged, *staged.rglob("*")]:
        old = current / node.relative_to(staged)
        if old.exists() and not old.is_symlink() and old.is_dir() == node.is_dir():
            mode = stat.S_IMODE(old.stat().st_mode)
            if node.is_dir():
                if mode & stat.S_ISGID:
                    require(old.stat().st_gid == node.stat().st_gid, f"group differs: {old}")
            else:
                require(not mode & (stat.S_ISUID | stat.S_ISGID), f"privileged file: {old}")
            node.chmod(mode)
            require(stat.S_IMODE(node.stat().st_mode) == mode, f"mode mismatch: {old}")


def locations(args):
    project = args.project.resolve()
    legacy = Path(os.environ.get("CODEX_HOME") or HOME / ".codex").absolute()
    return {
        "codex:user": HOME / ".agents/skills",
        "codex:repo": project / ".agents/skills",
        "codex:legacy": legacy / "skills",
        "claude": HOME / ".claude/skills",
        "cursor:user": HOME / ".cursor/skills",
        "cursor:project": project / ".cursor/skills",
    }


@dataclass
class Change:
    dst: Path
    src: Path | None
    before: str | None
    expected: str | None
    symlink: bool = False
    preserve: bool = False
    register: bool = True
    payload: bytes | None = None


def read_agy(raw):
    """Validate fields that can invalidate the whole manifest. Keep unrelated settings."""
    def unique(items):
        obj = dict(items)
        require(len(obj) == len(items), f"duplicate JSON key in {AGY}")
        return obj

    def invalid(value):
        raise ValueError(f"invalid JSON number in {AGY}: {value}")

    require(len(raw) <= AGY_MAX_BYTES, f"agy manifest exceeds T3 scan limit: {AGY}")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid)
    require(isinstance(data, dict), f"expected a JSON object in {AGY}")
    for group in ("inherits", "entries"):
        items = data.get(group, [])
        if items is None:
            continue
        require(isinstance(items, list), f"invalid {group} in {AGY}")
        for item in items:
            require(isinstance(item, dict) and isinstance(item.get("path"), str)
                    and item["path"].strip() and "\0" not in item["path"], f"invalid path in {AGY}")
            for key in ("include_only", "exclude"):
                values = item.get(key, [])
                require(values is None or isinstance(values, list) and all(isinstance(v, str) for v in values),
                        f"invalid {key} in {AGY}")
    return data


def agy_change(root, packages, excluded, managed):
    check_parents(AGY.parent)
    require(not AGY.is_symlink(), f"unexpected symlink: {AGY}")
    # T3 treats a manifest path containing SKILL.md as a single skill.
    require(not root.exists() or all(p.name.lower() != "skill.md" for p in root.iterdir()),
            f"unexpected SKILL.md at the shared collection root: {root}")
    omit = names(excluded)
    require(omit <= packages.keys(), f"unselected agy exclusions: {sorted(omit - packages.keys())}")
    visible = sorted(packages.keys() - omit)
    # An empty include_only would expose every directory, including unrelated skills.
    require(visible, "cannot exclude every agy skill")
    desired = {"path": str(root), "include_only": visible}
    print(f"agy manifest: {len(visible)} names from {root}")
    old = before = None
    config = {}
    if AGY.exists():
        require(AGY.is_file(), f"expected a file: {AGY}")
        mode = AGY.stat().st_mode
        with AGY.open("rb") as stream:
            raw = stream.read(AGY_MAX_BYTES + 1)
        old, before = hash_rows([(".", mode, raw)])
        config = read_agy(raw)
    if config.get("entries") is None:
        config["entries"] = []
    entries = config["entries"]
    matches = []
    for entry in entries:
        path = entry["path"]
        target = HOME / path[2:].lstrip("/") if path.startswith("~/") else AGY.parent / path
        if Path(os.path.normpath(target)) == root or target.resolve() == root:
            matches.append(entry)
    require(len(matches) <= 1, f"duplicate entries for {root} in {AGY}")
    if matches == [desired]:
        return None
    if matches or (old is not None and str(AGY) in managed):
        require(old is not None and managed.get(str(AGY)) == old,
                f"local agy settings conflict with this selection: {AGY}")
    if matches:
        matches[0].update(desired)
    else:
        entries.append(desired)
    payload = (json.dumps(config, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()
    require(len(payload) <= AGY_MAX_BYTES, f"agy manifest exceeds T3 scan limit: {AGY}")
    expected, _ = hash_rows([(".", stat.S_IFREG, payload)])
    return Change(AGY, None, before, expected, preserve=True, payload=payload)


def warn_codex_duplicates(roots, destination, packages):
    """Look for selected names in the other user roots without reading bodies."""
    for label in ("codex:user", "codex:legacy"):
        root = roots[label]
        if destination == root:
            continue
        if any(p.is_symlink() for p in (*reversed(root.parents), root)):
            print(f"warning: skipped linked Codex root {label}", file=sys.stderr)
            continue
        try:
            found = sorted(n for n in packages if (root / n).is_symlink()
                           or (root / n / "SKILL.md").is_file())
        except OSError as error:
            print(f"warning: could not check {label}: {error}", file=sys.stderr)
            continue
        if found:
            print(f"warning: possible duplicate Codex skills in {label}: {', '.join(found)}",
                  file=sys.stderr)


def plan(args, managed):
    packages, retired = catalog(args.profile)
    roots = locations(args)
    selected = set(args.tool or ["codex"])
    if "all" in selected:
        selected.update(("codex", "cursor", "claude"))
    if "agy" in selected:
        require(args.scope == "user", "agy uses --scope user")
        selected.add("codex")  # One shared package root, even when both targets are requested.
    entries = {}
    for label, root in roots.items():
        tool = label.split(":")[0]
        if tool not in selected or (tool == "cursor" and label != "cursor:" + args.cursor_scope):
            continue
        if tool == "codex" and label != "codex:" + args.scope:
            continue
        if tool == "codex":
            warn_codex_duplicates(roots, root, packages)
        if tool == "cursor":
            entries[root.parent / "rules" / BRIDGE] = REPO / "adapters/cursor" / BRIDGE
        entries.update({root / n: path for n, path in packages.items()})
        if args.prune:
            entries.update({root / n: None for n in retired})

    changes = []
    conflicts = []
    previous = None
    for dst, src in entries.items():
        check_parents(dst.parent)
        old, before = fingerprints(dst)
        link = args.method == "symlink" and src is not None
        if src is not None:
            check_parents(src.parent)
            content = digest(src)
            require(content and not src.is_symlink(), f"invalid source: {src}")
            new = "link:" + str(src) if link else content
        else:
            new = None
        if old == new:
            # An unrelated write must not adopt existing unmanaged copies.
            continue
        if src is None and dst.is_symlink():
            # A development install may now be dangling. Only replace the
            # link itself, and only if we installed this exact target.
            if managed.get(str(dst)) != old:
                conflicts.append(f"unrecognized retired symlink: {dst}")
                continue
        elif src is None:
            require(dst.is_dir() and not dst.is_symlink() and (dst / "SKILL.md").is_file(),
                    f"not a retired skill directory: {dst}")
            # A retired name may have been reused by another collection.
            # Check the complete old source, even when its bucket has changed.
            if managed.get(str(dst)) != old:
                if args.baseline and previous is None:
                    check_parents(args.baseline)
                    previous = package_paths(args.baseline, read_json(args.baseline / "manifest.json"))
                prior = previous.get(dst.name) if previous else None
                if prior is None or prior == dst or digest(prior) != old:
                    conflicts.append(f"unrecognized retired content: {dst} (check --baseline)")
                    continue
        elif dst.is_symlink():
            allowed = {src}
            if dst.name in ("bootstrap-shared-server", "obsidian-vault"):
                allowed.add(REPO / "skills/personal" / dst.name)
            if dst.resolve() not in allowed:
                message = "symlink into this repo" if dst.resolve().is_relative_to(REPO) else "foreign symlink"
                conflicts.append(f"{message}: {dst}")
                continue
        elif old is not None and src is not None:
            if link:
                conflicts.append(f"refusing to replace a copy with a symlink: {dst}")
                continue
            if managed.get(str(dst)) != old:
                prior = args.baseline / src.relative_to(REPO) if args.baseline else None
                if prior:
                    check_parents(prior.parent)
                if not prior or digest(prior) != old:
                    conflicts.append(f"unrecognized local content: {dst}")
                    continue
        changes.append(Change(dst, src, before, new, link, True))
    require(not conflicts, "\n".join(conflicts))
    if "agy" in selected:
        require(not args.manifest_only or not changes,
                f"--manifest-only requires current shared packages ({len(changes)} pending changes)")
        manifest = agy_change(roots["codex:user"], packages, args.agy_exclude, managed)
        if manifest:
            changes.append(manifest)
    print(f"Selected {len(packages)} skills per target ({args.profile or 'full catalog'}).")
    return changes


def rollback(args):
    require(re.fullmatch(r"[0-9a-f]{16}", args.rollback), "invalid rollback ID")
    folder = STATE / args.rollback
    check_parents(folder)
    record = folder / "plan.json"
    seal = read_json(folder / "seal.json")
    require(not record.is_symlink() and digest(record) == seal["digest"],
            f"damaged rollback plan: {folder}")
    saved = read_json(record)
    require(len(saved["changes"]) == seal["count"] > 0, "incomplete rollback plan")
    valid = set(locations(args).values())
    files = {root.parent / "rules" / BRIDGE for root in valid if root.parent.name == ".cursor"}
    if any(item["path"] == str(AGY) for item in saved["changes"]):
        files.add(AGY)
    parents = valid | {path.parent for path in files}
    removable = parents | {p.parent for p in parents if p.parent.name in CLIENT_DIRS}
    if AGY in files:
        removable.add(AGY.parent.parent)
    cleanup = {Path(x) for x in saved["created"]}
    require(cleanup <= removable, "invalid directory in rollback record")
    manifest = read_json(REPO / "manifest.json")
    allowed = {Path(x).name for x in manifest["skills"]} | names(manifest["deprecated_skill_names"])
    changes = []
    for i, item in enumerate(saved["changes"]):
        dst = Path(item["path"])
        require(dst.parent in valid or dst in files,
                f"rollback target outside selected roots (check --project or CODEX_HOME): {dst}")
        require(dst in files or dst.name in allowed,
                f"unknown rollback package (use the original release for this ID): {dst}")
        check_parents(dst.parent)
        actual = digest(dst, exact=True)
        if actual == item["before"]:
            continue
        interrupted = actual is None and not (folder / "complete").exists()
        require(actual == item["after"] or interrupted, f"changed since installation: {dst}")
        src = folder / str(i)
        content, exact = fingerprints(src)
        require(exact == item["before"], f"backup mismatch: {src}")
        if dst == AGY and content is not None:
            require(src.is_file() and not src.is_symlink(), f"invalid agy backup: {src}")
        # Older journals cannot prove ownership of the restored bytes.
        changes.append(Change(dst, src if item["before"] else None, actual, content,
                              register=item.get("managed_before") is True))
    return changes, cleanup


def remove_empty(dirs):
    for path in sorted(dirs, key=lambda p: len(p.parts), reverse=True):
        check_parents(path.parent)
        try:
            path.rmdir()
        except OSError as error:
            if error.errno not in (errno.ENOENT, errno.ENOTEMPTY, errno.EEXIST):
                raise


def undo_swap(dst, new, old, after, folder):
    # The staging name still exists if the second rename itself failed.
    installed = after is not None and not os.path.lexists(new)
    require(digest(dst, exact=True) == (after if installed else None),
            f"concurrent edit preserved at {dst}. Inspect backups in {folder}")
    if installed:
        os.rename(dst, new)
    if os.path.lexists(old):
        os.rename(old, dst)


def publish_manifest(new, item, undo, folder):
    """Publish a complete file without a missing-file window during refresh."""
    old = new.parent / "old"

    def restore():
        require(digest(AGY, exact=True) == item["after"],
                f"concurrent edit preserved at {AGY}. Inspect backups in {folder}")
        if item["before"] is None:
            AGY.unlink()
        else:
            os.replace(old, AGY)

    if item["before"] is None:
        os.link(new, AGY)  # Fails if a new user manifest appeared after planning.
    else:
        os.link(AGY, old, follow_symlinks=False)
        require(digest(old, exact=True) == item["before"] and old.samefile(AGY),
                f"changed while staging: {AGY}")
        os.replace(new, AGY)
    undo.callback(restore)
    # A writer can have the old file open across the atomic replace.
    require(digest(old, exact=True) == item["before"], f"changed during replacement: {AGY}")


def apply(changes, managed, created):
    """Prepare and verify the whole set before replacing any live package."""
    transaction = secrets.token_hex(8)
    folder = STATE / transaction
    folder.mkdir(mode=0o700)
    journal = []
    staged = []
    with ExitStack() as scratch:
        stages = {}
        for i, change in enumerate(changes):
            dst = change.dst
            # Only remove directories created here, never pre-existing empty roots.
            for directory in (dst.parent.parent, dst.parent):
                if not directory.exists():
                    directory.mkdir(parents=True, mode=0o700 if dst == AGY else 0o777)
                    if dst == AGY or directory == dst.parent or directory.name in CLIENT_DIRS:
                        created.add(directory)
            # Keep staging outside discovery roots and identifiable after a hard exit.
            client = dst.parent.parent
            if client not in stages:
                stages[client] = Path(scratch.enter_context(tempfile.TemporaryDirectory(
                    prefix=f".curated-{transaction}-", dir=client)))
            tmp = stages[client] / str(i)
            tmp.mkdir(mode=0o700)
            new = tmp / "new"
            if change.payload is not None:
                new.write_bytes(change.payload)
                new.chmod(0o600)
            elif change.src is not None:
                if change.symlink:
                    new.symlink_to(change.src)
                else:
                    copy_node(change.src, new)
            require(digest(new) == change.expected, f"staging mismatch: {dst}")
            if change.preserve and change.expected and not change.symlink:
                preserve_modes(dst, new)
            backup = folder / str(i)
            if change.before is not None:
                copy_node(dst, backup)
            content, exact = fingerprints(backup)
            require(exact == change.before, f"backup mismatch: {dst}")
            owned = content is not None and managed.get(str(dst)) == content
            journal.append(dict(path=str(dst), before=change.before, after=digest(new, exact=True),
                                managed_before=owned))
            staged.append(new)
        write_json(folder / "plan.json", dict(changes=journal, created=sorted(map(str, created))))
        write_json(folder / "seal.json", dict(digest=digest(folder / "plan.json"), count=len(journal)))
        print(f"Rollback ID: {transaction}", flush=True)
        with ExitStack() as undo:
            for change, new, item in zip(changes, staged, journal):
                dst = change.dst
                check_parents(dst.parent)
                require(digest(dst, exact=True) == change.before, f"changed during installation: {dst}")
                if dst == AGY and change.expected is not None:
                    publish_manifest(new, item, undo, folder)
                else:
                    old = new.parent / "old"
                    if change.before is not None:
                        os.rename(dst, old)
                    undo.callback(undo_swap, dst, new, old, item["after"], folder)
                    require(digest(old, exact=True) == change.before, f"changed while moving: {dst}")
                    if change.expected is not None:
                        os.rename(new, dst)
                if change.expected is not None and change.register:
                    managed[str(dst)] = change.expected
                else:
                    managed.pop(str(dst), None)
            for change, item in zip(changes, journal):
                require(digest(change.dst, exact=True) == item["after"],
                        f"installed bytes differ: {change.dst}")
            (folder / "complete").touch(exist_ok=False)
            write_json(RECEIPT, managed)
            undo.pop_all()


def run(args):
    managed = read_json(RECEIPT) if RECEIPT.exists() or RECEIPT.is_symlink() else {}
    require(isinstance(managed, dict), "invalid local installation receipt")
    if args.rollback:
        changes, cleanup = rollback(args)
    else:
        changes, cleanup = plan(args, managed), set()
    for item in changes:
        action = "remove" if item.expected is None else "add" if item.before is None else "update"
        print(f"{action} {item.dst}")
    print(f"Changes: {len(changes)}")
    if args.check:
        return int(bool(changes))
    if changes and not args.dry_run:
        created = set()
        try:
            apply(changes, managed, created)
        except BaseException:
            remove_empty(created)
            raise
        remove_empty(cleanup)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--tool", action="append", choices=["codex", "claude", "cursor", "agy", "all"],
                        help="repeat for multiple targets. 'all' keeps Codex, Claude and Cursor. "
                             "Add --tool agy explicitly to register shared user skills for Antigravity")
    parser.add_argument("--agy-exclude", action="append", default=[], metavar="NAME",
                        help="omit a selected name from the agy manifest only (repeatable)")
    parser.add_argument("--manifest-only", action="store_true",
                        help="with --tool agy, fail if any shared package would change")
    parser.add_argument("--profile", help="workstation, macbook or compute (default target: codex)")
    parser.add_argument("--method", default="copy", choices=["copy", "symlink"])
    parser.add_argument("--scope", default="user", choices=["user", "repo", "legacy"])
    parser.add_argument("--cursor-scope", default="project", choices=["user", "project"])
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument("--baseline", type=Path, help="trusted previous source tree for unmanaged copies")
    parser.add_argument("--include-personal", action="store_true", help="deprecated no-op")
    parser.add_argument("--prune", action="store_true", help="back up and remove retired skill names")
    parser.add_argument("--rollback", metavar="ID", help="restore a verified local backup")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="show actions without writing")
    mode.add_argument("--check", action="store_true", help="read only, exit 1 for pending changes")
    args = parser.parse_args()
    if args.include_personal:
        print("warning: --include-personal is deprecated", file=sys.stderr)
    if args.manifest_only:
        require(set(args.tool or []) == {"agy"} and not args.prune,
                "--manifest-only requires --tool agy alone without --prune")
    if args.agy_exclude:
        require("agy" in (args.tool or []), "--agy-exclude requires --tool agy")
    if args.rollback is not None:
        require(args.rollback and not (args.tool or args.profile or args.prune or args.baseline
                                        or args.method != "copy" or args.include_personal),
                "rollback cannot be combined with installation options")
    else:
        require(args.tool or args.profile, "--tool or --profile is required")
    if args.baseline:
        args.baseline = args.baseline.resolve()
        require((args.baseline / "manifest.json").is_file(), "baseline must be a previous source tree")
    check_parents(STATE)
    if STATE.exists():
        mode = STATE.stat()
        require(mode.st_uid == os.getuid() and mode.st_mode & 0o077 == 0,
                f"expected private state directory: {STATE}")
    if args.dry_run or args.check:
        return run(args)
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(STATE, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return run(args)
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(2)
