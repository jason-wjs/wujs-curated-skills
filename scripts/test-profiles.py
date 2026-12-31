#!/usr/bin/env python3
"""Run the public CLI against disposable homes. No live agent or network."""
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
COMPUTE = ["--profile", "compute"]
DUAL = [*COMPUTE, "--tool", "codex", "--tool", "cursor", "--cursor-scope", "user"]


class InstallerCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / "home with spaces"
        self.home.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), PYTHONDONTWRITEBYTECODE="1")
        self.env.pop("CODEX_HOME", None)
        self.root = self.home / ".agents/skills"
        self.cursor = self.home / ".cursor/skills"
        self.state = self.home / ".local/state/wujs-curated-skills"
        self.repo = REPO

    def fixture(self):
        self.repo = self.base / "release"
        for path in ("skills", "adapters", "scripts"):
            shutil.copytree(REPO / path, self.repo / path)
        shutil.copy2(REPO / "manifest.json", self.repo)
        return self.repo / "manifest.json"

    def cli(self, *args, code=0, command=None):
        cmd = command or ["bash", str(self.repo / "scripts/install.sh")]
        result = subprocess.run([*cmd, *args], cwd=self.base, env=self.env,
                                capture_output=True, text=True)
        out = result.stdout + result.stderr
        self.assertNotIn("Traceback", out)
        self.assertEqual(code, result.returncode, out)
        return out

    def install(self, *options):
        out = self.cli(*options)
        return re.search(r"Rollback ID: ([a-f0-9]{16})", out)[1]

    def injected(self, body, args=COMPUTE, code=2):
        script = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv.pop(1))
import install
root = Path.home() / '.agents/skills'
""" + body + """
try:
    sys.exit(install.main())
except (OSError, ValueError) as exc:
    print(exc, file=sys.stderr)
    sys.exit(2)
"""
        return self.cli(*args, code=code, command=[
            sys.executable, "-B", "-c", script, str(self.repo / "scripts")])


class Profiles(InstallerCase):
    def test_preview_check_and_counts(self):
        for profile, count in (("workstation", 30), ("macbook", 28), ("compute", 10)):
            args = ["--profile", profile]
            self.assertIn(f"Changes: {count}\n", self.cli(*args, "--dry-run"))
            self.cli(*args, "--check", code=1)
        self.assertEqual([], list(self.home.iterdir()))
        self.cli("--profile", "missing", "--dry-run", code=2)
        self.cli("--rollback", "../other", code=2)

    def test_codex_duplicate_warning_respects_scope_and_leaves_both_alone(self):
        custom = self.home / "other codex"
        self.env["CODEX_HOME"] = str(custom)
        other = custom / "skills"
        for name in ("catch-up", "foreign", "paper-writing"):
            (other / name).mkdir(parents=True)
            (other / name / "SKILL.md").write_text("private")
        warning = "possible duplicate Codex skills in codex:legacy: catch-up"
        out = self.cli(*COMPUTE, "--dry-run")
        self.assertIn(warning + "\n", out)
        self.assertFalse(self.root.exists())
        self.install(*COMPUTE)
        self.assertIn(warning, self.cli(*COMPUTE, "--check"))
        self.assertNotIn("duplicate", self.cli(*COMPUTE, "--tool", "claude", "--dry-run"))
        self.assertIn("codex:user:", self.cli(*COMPUTE, "--scope", "repo", "--dry-run"))
        self.assertEqual("private", (other / "catch-up/SKILL.md").read_text())
        self.assertNotEqual("private", (self.root / "catch-up/SKILL.md").read_text())

    def test_macbook_preserves_foreign_and_excluded_skills(self):
        for name in ("teach", "foreign"):
            path = self.root / name
            path.mkdir(parents=True)
            (path / "local").write_text(name)
        args = ["--profile", "macbook"]
        tx = self.install(*args)
        self.cli(*args, "--check")
        self.assertFalse((self.root / "bootstrap-shared-server").exists())
        self.assertTrue((self.root / "paper-writing/SKILL.md").is_file())
        self.assertTrue((self.root / "general-writing/references/editing-contract.md").is_file())
        self.cli("--rollback", tx)
        self.assertEqual({"teach", "foreign"}, {p.name for p in self.root.iterdir()})
        for name in ("teach", "foreign"):
            self.assertEqual(name, (self.root / name / "local").read_text())

    def test_dual_target_idempotent_and_reversible(self):
        tx = self.install(*DUAL)
        self.assertEqual(0o700, self.state.stat().st_mode & 0o777)
        before = {p: p.stat().st_mtime_ns for p in self.home.rglob("*")}
        self.cli(*DUAL, "--check")
        self.assertIn("Changes: 0\n", self.cli(*DUAL))
        self.cli("--rollback", tx, "--dry-run")
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.home.rglob("*")})
        for root in (self.root, self.cursor):
            self.assertEqual(10, len(list(root.iterdir())))
            self.assertTrue((root / "codebase-design/DEEPENING.md").is_file())
            self.assertFalse((root / "writing").exists())
        self.cli("--rollback", tx)
        self.assertFalse(self.root.exists())
        self.assertFalse(self.cursor.exists())
        self.assertIn("Changes: 0\n", self.cli("--rollback", tx))

    def test_baseline_adoption_receipt_and_permissions(self):
        self.fixture()
        src = self.repo / "skills/productivity/catch-up"
        path = self.root / "catch-up"
        path.parent.mkdir(parents=True)
        shutil.copytree(src, path)
        entry = path / "SKILL.md"
        original = entry.read_bytes()
        entry.chmod(0o600)
        (src / "SKILL.md").write_bytes(original + b"\nrevised\n")
        self.cli(*COMPUTE, code=2)
        self.assertEqual([path], list(self.root.iterdir()))
        tx = self.install(*COMPUTE, "--baseline", str(REPO))
        self.assertEqual(0o600, entry.stat().st_mode & 0o777)
        self.assertIn(b"revised", entry.read_bytes())
        (src / "SKILL.md").write_bytes(original + b"\nv3\n")
        second = self.install(*COMPUTE)
        self.assertIn(b"v3", entry.read_bytes())
        self.cli("--rollback", tx, code=2)
        self.cli("--rollback", second)
        self.cli("--rollback", tx)
        self.assertEqual(original, entry.read_bytes())
        self.assertEqual(0o600, entry.stat().st_mode & 0o777)

    def test_drift_in_either_target_blocks_all_updates_and_rollback(self):
        tx = self.install(*DUAL)
        first = self.root / "code-review/SKILL.md"
        last = self.cursor / "pueue/local.md"
        last.write_text("private edit")
        self.cli(*DUAL, "--baseline", str(REPO), code=2)
        self.cli("--rollback", tx, code=2)
        self.assertTrue(first.exists())
        self.assertEqual("private edit", last.read_text())
        last.unlink()
        first.chmod((first.stat().st_mode & 0o777) ^ 0o200)
        self.cli("--rollback", tx, code=2)
        self.assertTrue((self.cursor / "pueue/SKILL.md").exists())

    def test_altered_backup_refused_before_rollback(self):
        path = self.root / "catch-up"
        path.parent.mkdir(parents=True)
        shutil.copytree(REPO / "skills/productivity/catch-up", path)
        self.fixture()
        (self.repo / "skills/productivity/catch-up/SKILL.md").write_text("new")
        tx = self.install(*COMPUTE, "--baseline", str(REPO))
        backup = self.state / tx
        saved = next(backup.glob("*/SKILL.md"))
        saved.write_text("damaged")
        self.cli("--rollback", tx, code=2)
        self.assertEqual("new", (path / "SKILL.md").read_text())
        self.assertEqual(10, len(list(self.root.iterdir())))

    def test_linked_parents_and_nested_links_refused(self):
        self.root.parent.mkdir()
        outside = self.base / "outside"
        outside.mkdir()
        self.root.symlink_to(outside)
        self.cli(*COMPUTE, code=2)
        self.assertEqual([], list(outside.iterdir()))
        self.root.unlink()
        path = self.root / "catch-up"
        path.mkdir(parents=True)
        (path / "SKILL.md").symlink_to(outside / "absent")
        self.cli(*COMPUTE, code=2)
        self.assertTrue((path / "SKILL.md").is_symlink())
        self.assertEqual([path], list(self.root.iterdir()))

    def test_bridge_symlink_cannot_redirect_a_copy(self):
        dest = self.cursor.parent / "rules/wujs-curated-skills.mdc"
        dest.parent.mkdir(parents=True)
        external = self.base / "personal"
        external.write_text("safe")
        dest.symlink_to(external)
        self.cli(*DUAL, code=2)
        self.assertFalse(self.root.exists())
        self.assertEqual("safe", external.read_text())

    def test_bad_catalog_or_incomplete_profile_fails_before_copy(self):
        path = self.fixture()
        data = json.loads(path.read_text())
        for bad in (["tdd"], ["grilling"], ["unknown"], ["paper-writing"], ["catch-up"] * 2, []):
            data["profiles"]["compute"] = {"include": bad}
            path.write_text(json.dumps(data))
            self.cli(*COMPUTE, code=2)
        for entry in ("../skills/x", "./skills/tools/missing", data["skills"][0]):
            path.write_text(json.dumps(dict(data, skills=data["skills"] + [entry])))
            self.cli("--tool", "codex", code=2)
        self.assertFalse(self.root.exists())

    def test_replace_handoff_and_restore_previous_menu(self):
        manifest = self.fixture()
        data = json.loads(manifest.read_text())
        old = self.repo / "skills/productivity/handoff"
        old.mkdir()
        (old / "SKILL.md").write_text("---\nname: handoff\n---\nold note")
        previous = json.loads(json.dumps(data))
        previous["deprecated_skill_names"].remove("handoff")
        previous["skills"].remove("./skills/productivity/catch-up")
        previous["skills"].append("./skills/productivity/handoff")
        selection = previous["profiles"]["compute"]["include"]
        selection[selection.index("catch-up")] = "handoff"
        manifest.write_text(json.dumps(previous))
        args = [*DUAL, "--tool", "agy"]
        self.install(*args)
        menu = self.home / ".gemini/config/skills.json"
        before = menu.read_bytes()
        manifest.write_text(json.dumps(data))
        tx = self.install(*args, "--prune")
        self.cli(*args, "--prune", "--check")
        self.assertNotIn(b'"handoff"', menu.read_bytes())
        self.assertIn(b'"catch-up"', menu.read_bytes())
        for root in (self.root, self.cursor):
            self.assertFalse((root / "handoff").exists())
            self.assertTrue((root / "catch-up/continuity.md").is_file())
        self.cli("--rollback", tx)
        self.assertEqual(menu.read_bytes(), before)
        for root in (self.root, self.cursor):
            self.assertTrue((root / "handoff/SKILL.md").is_file())
            self.assertFalse((root / "catch-up").exists())

    def test_prune_refuses_an_unrecognized_directory_across_targets(self):
        own = self.cursor / "diagnose"
        own.mkdir(parents=True)
        (own / "SKILL.md").write_text("private")
        for mode in (["--dry-run"], ["--check"], []):
            out = self.cli(*DUAL, "--prune", *mode, code=2)
            self.assertIn("unrecognized retired", out)
            self.assertFalse(self.root.exists())
            self.assertEqual([own], list(self.cursor.iterdir()))
            self.assertEqual("private", (own / "SKILL.md").read_text())

    def test_prune_only_accepts_an_unchanged_managed_copy(self):
        manifest = self.fixture()
        data = json.loads(manifest.read_text())
        old = self.repo / "skills/productivity/diagnose"
        old.mkdir()
        (old / "SKILL.md").write_text("legacy")
        prior = dict(data, skills=data["skills"] + ["skills/productivity/diagnose"],
                     deprecated_skill_names=[])
        manifest.write_text(json.dumps(prior))
        self.install("--tool", "codex")
        manifest.write_text(json.dumps(data))
        extra = self.root / "diagnose/notes"
        extra.write_text("my notes")
        self.cli(*COMPUTE, "--prune", code=2)
        self.assertEqual("my notes", extra.read_text())
        extra.unlink()
        self.cli(*COMPUTE, "--check")
        tx = self.install(*COMPUTE, "--prune")
        self.assertFalse(extra.parent.exists())
        self.cli("--rollback", tx)
        self.assertEqual("legacy", (extra.parent / "SKILL.md").read_text())
        self.install(*COMPUTE, "--prune")
        self.assertFalse(extra.parent.exists())

    def test_pruned_directory_is_recoverable(self):
        stale = self.root / "diagnose"
        stale.mkdir(parents=True)
        (stale / "SKILL.md").write_text("legacy skill")
        (stale / "example").write_text("old bytes")
        base = self.base / "previous"
        src = base / "skills/productivity/diagnose"
        src.mkdir(parents=True)
        (base / "manifest.json").write_text(json.dumps({"skills": ["skills/productivity/diagnose"]}))
        (src / "SKILL.md").write_text("legacy skill")
        self.cli(*COMPUTE, "--prune", "--baseline", str(base), code=2)
        (src / "example").write_text("old bytes")
        tx = self.install(*COMPUTE, "--prune", "--baseline", str(base))
        self.assertFalse(stale.exists())
        self.cli("--rollback", tx)
        self.assertEqual("old bytes", (stale / "example").read_text())

    def test_restore_unmanaged_baseline_does_not_grant_future_pruning(self):
        path = self.root / "writing"
        path.mkdir(parents=True)
        (path / "SKILL.md").write_text("old copy")
        base = self.base / "previous"
        shutil.copytree(path, base / "skills/writing/writing")
        (base / "manifest.json").write_text(json.dumps({"skills": ["skills/writing/writing"]}))
        tx = self.install(*COMPUTE, "--prune", "--baseline", str(base))
        self.cli("--rollback", tx)
        self.assertEqual("old copy", (path / "SKILL.md").read_text())
        self.assertNotIn(str(path), json.loads((self.state / "installed.json").read_text()))
        self.cli(*COMPUTE, "--prune", "--dry-run", code=2)

    def test_legacy_rollback_restores_content_without_claiming_ownership(self):
        # Earlier installers could prune a same-name directory without proving
        # ownership. Model such a completed removal with its original journal.
        path = self.root / "writing"
        path.parent.mkdir(parents=True)
        tx = "a" * 16
        folder = self.state / tx
        backup = folder / "0"
        backup.mkdir(parents=True)
        self.state.chmod(0o700)
        (backup / "SKILL.md").write_text("personal")
        (backup / "notes").write_text("preserve")
        (folder / "complete").touch()
        import runpy
        helpers = runpy.run_path(str(REPO / "scripts/install.py"))
        digest = helpers["digest"]
        record = folder / "plan.json"
        record.write_text(json.dumps({"created": [], "changes": [
            dict(path=str(path), before=digest(backup, exact=True), after=None)]}))
        (folder / "seal.json").write_text(json.dumps({"digest": digest(record), "count": 1}))
        self.cli("--rollback", tx)
        self.assertEqual("personal", (path / "SKILL.md").read_text())
        self.cli(*COMPUTE, "--prune", code=2)
        self.assertEqual("preserve", (path / "notes").read_text())

    def test_prune_and_restore_only_receipted_retired_links_even_if_dangling(self):
        manifest = self.fixture()
        data = json.loads(manifest.read_text())
        old = self.repo / "skills/productivity/grill-me"
        old.mkdir()
        (old / "SKILL.md").write_text("legacy")
        manifest.write_text(json.dumps(dict(data, skills=data["skills"] + ["skills/productivity/grill-me"],
                                            deprecated_skill_names=[])))
        self.install("--tool", "codex", "--method", "symlink")
        manifest.write_text(json.dumps(data))
        link = self.root / "grill-me"
        self.assertEqual(old, link.resolve())
        shutil.rmtree(old)
        self.assertTrue(link.is_symlink())
        self.cli(*COMPUTE, "--prune", "--dry-run")
        tx = self.install(*COMPUTE, "--prune")
        self.assertFalse(link.is_symlink())
        self.cli("--rollback", tx)
        self.assertEqual(str(old), os.readlink(link))
        link.unlink()
        link.symlink_to(self.base / "unrelated")
        self.cli(*COMPUTE, "--prune", code=2)
        self.assertEqual(str(self.base / "unrelated"), os.readlink(link))

    def test_prune_of_foreign_link_never_follows_or_unlinks_it(self):
        self.root.mkdir(parents=True)
        target = self.base / "external"
        target.mkdir()
        (target / "SKILL.md").write_text("personal")
        (self.root / "writing").symlink_to(target)
        self.cli(*COMPUTE, "--prune", code=2)
        self.assertTrue((self.root / "writing").is_symlink())
        self.assertEqual("personal", (target / "SKILL.md").read_text())
        self.assertEqual([self.root / "writing"], list(self.root.iterdir()))

    def test_matching_unmanaged_content_remains_unmanaged_on_partial_install(self):
        own = self.root / "catch-up"
        shutil.copytree(REPO / "skills/productivity/catch-up", own)
        self.install(*COMPUTE)
        self.assertNotIn(str(own), json.loads((self.state / "installed.json").read_text()))
        self.fixture()
        (self.repo / "skills/productivity/catch-up/SKILL.md").write_text("new upstream")
        self.cli(*COMPUTE, code=2)
        self.install(*COMPUTE, "--baseline", str(REPO))
        self.assertEqual("new upstream", (own / "SKILL.md").read_text())

    def test_rollback_distinguishes_retired_name_and_wrong_root(self):
        manifest = self.fixture()
        tx = self.install(*COMPUTE)
        data = json.loads(manifest.read_text())
        data["skills"].remove("./skills/productivity/catch-up")
        manifest.write_text(json.dumps(data))
        out = self.cli("--rollback", tx, code=2)
        self.assertIn("original release", out)
        self.assertTrue((self.root / "catch-up/SKILL.md").is_file())
        data["deprecated_skill_names"].append("catch-up")
        manifest.write_text(json.dumps(data))
        self.cli("--rollback", tx)
        self.assertFalse(self.root.exists())

    def test_prune_leaves_a_same_named_file_alone(self):
        self.root.mkdir(parents=True)
        note = self.root / "diagnose"
        note.write_text("personal notes")
        self.cli(*COMPUTE, "--prune", code=2)
        self.assertEqual("personal notes", note.read_text())
        self.assertEqual([note], list(self.root.iterdir()))

    def test_truncated_but_valid_plan_is_refused(self):
        tx = self.install(*COMPUTE)
        plan = self.state / tx / "plan.json"
        data = json.loads(plan.read_text())
        data["changes"].pop()
        plan.write_text(json.dumps(data))
        self.assertIn("damaged rollback plan", self.cli("--rollback", tx, code=2))
        self.assertEqual(10, len(list(self.root.iterdir())))

    def test_shared_directory_mode_survives_update(self):
        self.fixture()
        self.install(*COMPUTE)
        local = self.root / "catch-up"
        local.chmod(0o2775)
        if local.stat().st_mode & 0o7777 != 0o2775:
            self.skipTest("filesystem does not support setgid directories")
        src = self.repo / "skills/productivity/catch-up/SKILL.md"
        src.write_bytes(src.read_bytes() + b"\nrevision\n")
        tx = self.install(*COMPUTE)
        self.assertEqual(0o2775, local.stat().st_mode & 0o7777)
        self.cli("--rollback", tx)
        self.assertEqual(0o2775, local.stat().st_mode & 0o7777)

    def test_second_writer_is_refused(self):
        self.state.mkdir(mode=0o700, parents=True)
        fd = os.open(self.state, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.cli(*COMPUTE, code=2)
            self.assertFalse(self.root.exists())
        finally:
            os.close(fd)

    def test_abrupt_exit_leaves_one_identifiable_stage_per_client(self):
        out = self.injected("""
rename = os.rename
def interrupt(src, dst):
    rename(src, dst)
    if src.name == 'new' and dst.parent == root:
        os._exit(77)
os.rename = interrupt
""", args=DUAL, code=77)
        tx = re.search(r"Rollback ID: ([a-f0-9]{16})", out)[1]
        for root in (self.root, self.cursor):
            stages = list(root.parent.glob(".curated-*"))
            self.assertEqual(1, len(stages))
            self.assertTrue(stages[0].name.startswith(f".curated-{tx}-"))
            self.assertEqual(0o700, stages[0].stat().st_mode & 0o777)
            self.assertFalse(list(root.glob(".curated-*")))
        self.assertTrue(list(self.root.iterdir()))
        self.cli("--rollback", tx)
        self.cli("--rollback", tx, "--check")
        for root in (self.root, self.cursor):
            self.assertFalse(list(root.glob("*")))
            self.assertEqual(1, len(list(root.parent.glob(".curated-*"))))

    def test_edit_after_initial_read_stops_replacement(self):
        self.fixture()
        self.install(*COMPUTE)
        src = self.repo / "skills/engineering/code-review/SKILL.md"
        src.write_bytes(src.read_bytes() + b"\nrevision\n")
        self.injected("""
original = install.fingerprints
def edit(path):
    pair = original(path)
    if path == root / 'code-review':
        (path / 'SKILL.md').write_text('concurrent change')
        install.fingerprints = original
    return pair
install.fingerprints = edit
""")
        self.assertEqual("concurrent change", (self.root / "code-review/SKILL.md").read_text())

    def test_automatic_undo_never_discards_a_concurrent_edit(self):
        self.fixture()
        self.install(*COMPUTE)
        for name in ("code-review", "deslop"):
            src = self.repo / "skills/engineering" / name / "SKILL.md"
            src.write_bytes(src.read_bytes() + b"\nrevision\n")
        out = self.injected("""
original = os.rename
def edit(src, dst):
    if src.name == 'new' and dst.name == 'deslop':
        (root / 'code-review/local').write_text('mine')
        raise OSError('simulated failure')
    original(src, dst)
os.rename = edit
""")
        self.assertIn("concurrent edit preserved", out)
        self.assertEqual("mine", (self.root / "code-review/local").read_text())
        self.assertEqual((REPO / "skills/engineering/deslop/SKILL.md").read_text(),
                         (self.root / "deslop/SKILL.md").read_text())

    def test_second_swap_failure_restores_first(self):
        self.fixture()
        self.install(*COMPUTE)
        names = ["code-review", "deslop"]
        for name in names:
            (self.repo / "skills/engineering" / name / "SKILL.md").write_text("update")
        # Fail only a single in-process rename. No production fault-injection flag.
        result = self.injected("""
rename = os.rename
def fail(src, dst):
    if src.name == 'new' and dst.name == 'deslop':
        raise OSError('simulated second swap failure')
    rename(src, dst)
os.rename = fail
""")
        self.assertIn("simulated second swap failure", result)
        for name in names:
            self.assertEqual((REPO / "skills/engineering" / name / "SKILL.md").read_bytes(),
                             (self.root / name / "SKILL.md").read_bytes())
        self.assertFalse(list(self.root.parent.glob(".curated-*")))


class Antigravity(InstallerCase):
    args = [*COMPUTE, "--tool", "agy"]

    def setUp(self):
        super().setUp()
        self.config = self.home / ".gemini/config/skills.json"
        self.receipt = self.state / "installed.json"
        self.catalog = json.loads((REPO / "manifest.json").read_text())
        self.selection = sorted(self.catalog["profiles"]["compute"]["include"])

    def manifest(self, names):
        return {"entries": [{"path": str(self.root), "include_only": names}]}

    def test_preview_and_combined_install_use_one_root(self):
        args = [*self.args, "--tool", "codex", "--tool", "agy"]
        self.assertIn(f"Changes: {len(self.selection) + 1}\n", self.cli(*args, "--dry-run"))
        self.cli(*args, "--check", code=1)
        self.assertEqual([], list(self.home.iterdir()))
        tx = self.install(*args)
        self.assertEqual(self.manifest(self.selection), json.loads(self.config.read_bytes()))
        self.assertEqual(0o600, self.config.stat().st_mode & 0o777)
        self.assertEqual(self.selection, sorted(p.name for p in self.root.iterdir()))
        self.assertFalse((self.config.parent / "skills").exists())
        self.assertEqual(len(self.selection) + 1, len(json.loads(self.receipt.read_text())))
        self.cli(*args, "--check")
        self.cli(*COMPUTE, "--check")
        self.cli("--rollback", tx)
        self.assertFalse(self.config.parent.parent.exists())
        self.assertFalse(self.root.exists())
        self.assertEqual({}, json.loads(self.receipt.read_text()))

    def test_all_accepts_explicit_agy_without_double_install(self):
        args = [*self.args, "--tool", "all", "--cursor-scope", "user"]
        self.assertIn(f"Changes: {3 * len(self.selection) + 2}\n", self.cli(*args, "--dry-run"))
        self.assertEqual([], list(self.home.iterdir()))

    def test_existing_shared_tree_is_unchanged_by_manifest_and_rollback(self):
        self.install("--profile", "workstation")
        extra = self.root / "third-party"
        extra.mkdir()
        (extra / "SKILL.md").write_text("unrelated")
        other = self.home / "provider-owned"
        self.env["GEMINI_HOME"] = str(other)
        self.config.parent.mkdir(parents=True)
        original = self.receipt.read_bytes()
        packages = {p: p.stat().st_ino for p in self.root.rglob("*")}
        args = ["--tool", "agy", "--profile", "macbook", "--manifest-only", "--agy-exclude", "catch-up"]
        self.assertIn(f"add {self.config}\nChanges: 1\n", self.cli(*args, "--dry-run"))
        tx = self.install(*args)
        skip = set(self.catalog["profiles"]["macbook"]["exclude"]) | {"catch-up"}
        expected = sorted({Path(p).name for p in self.catalog["skills"]} - skip)
        self.assertEqual(self.manifest(expected), json.loads(self.config.read_bytes()))
        self.cli(*args, "--check")
        self.assertIn("Changes: 1\n", self.cli("--rollback", tx, "--dry-run"))
        self.cli("--rollback", tx)
        self.assertEqual(original, self.receipt.read_bytes())
        self.assertEqual(packages, {p: p.stat().st_ino for p in self.root.rglob("*")})
        self.assertTrue(self.config.parent.is_dir())
        self.assertFalse(self.config.exists())
        self.assertFalse(other.exists())

    def test_manifest_only_rejects_package_changes_and_unsafe_combinations(self):
        self.cli(*self.args, "--manifest-only", code=2)
        self.assertFalse(self.root.exists())
        self.install(*COMPUTE)
        for flags in [("--prune",), ("--tool", "cursor"), ("--tool", "all")]:
            self.cli(*self.args, "--manifest-only", *flags, code=2)
        self.cli(*COMPUTE, "--manifest-only", code=2)
        self.cli(*COMPUTE, "--agy-exclude", "catch-up", code=2)
        self.cli(*self.args, "--scope", "repo", code=2)
        self.cli(*self.args, "--scope", "legacy", code=2)
        self.cli(*self.args, "--agy-exclude", "research", code=2)
        self.cli(*self.args, *[v for name in self.selection for v in ("--agy-exclude", name)], code=2)
        (self.root / "skill.md").write_text("root file masks this collection")
        self.cli(*self.args, code=2)
        self.assertFalse(self.config.exists())

    def test_merge_refresh_and_restore_keep_personal_settings_and_modes(self):
        self.config.parent.mkdir(parents=True)
        personal = {"inherits": [{"path": "../shared/skills.json", "exclude": ["one"]}],
                    "entries": [{"path": "~/其他", "include_only": ["two"]}], "custom": {"a": True}}
        original = json.dumps(personal, ensure_ascii=False).encode()
        self.config.write_bytes(original)
        self.config.chmod(0o640)
        tx = self.install(*self.args)
        first = self.config.read_bytes()
        personal["entries"].extend(self.manifest(self.selection)["entries"])
        self.assertEqual(personal, json.loads(first))
        self.assertEqual(0o640, self.config.stat().st_mode & 0o777)
        refresh = self.install(*self.args, "--agy-exclude", "catch-up")
        personal["entries"][-1]["include_only"].remove("catch-up")
        self.assertEqual(personal, json.loads(self.config.read_bytes()))
        self.cli("--rollback", tx, code=2)
        self.cli("--rollback", refresh)
        self.assertEqual(first, self.config.read_bytes())
        self.cli("--rollback", tx)
        self.assertEqual(original, self.config.read_bytes())
        self.assertEqual(0o640, self.config.stat().st_mode & 0o777)
        self.assertNotIn(str(self.config), json.loads(self.receipt.read_text()))

    def test_identical_personal_entry_is_not_adopted(self):
        self.config.parent.mkdir(parents=True)
        original = json.dumps(self.manifest(self.selection)).encode()
        self.config.write_bytes(original)
        tx = self.install(*self.args)
        self.assertNotIn(str(self.config), json.loads(self.receipt.read_text()))
        self.cli(*self.args, "--agy-exclude", "catch-up", code=2)
        self.cli("--rollback", tx)
        self.assertEqual(original, self.config.read_bytes())

    def test_damaged_or_ambiguous_configs_stop_all_targets(self):
        self.config.parent.mkdir(parents=True)
        candidates = ["{", "[]", '{"entries": [], "entries": []}', '{"test": NaN}',
                      '{"entries": {}}', '{"inherits":[{"path":0}]}', '{"entries":[{}]}',
                      '{"entries":[{"path":"x","exclude":1}]}',
                      '{"entries":[{"path":"x","include_only":[{}]}]}',
                      '{"entries":[{"path":"~/.agents/skills/"}]}',
                      '{"entries":[{"path":"../../.agents/skills"}]}',
                      json.dumps({"entries": self.manifest(self.selection)["entries"] * 2})]
        for body in candidates:
            with self.subTest(body=body):
                self.config.write_text(body)
                self.cli(*self.args, "--tool", "claude", code=2)
                self.assertFalse(self.root.exists())
                self.assertFalse((self.home / ".claude").exists())
                self.assertEqual(body, self.config.read_text())

    def test_manifest_and_parent_symlinks_are_refused(self):
        other = self.base / "other"
        other.mkdir()
        self.config.parent.parent.mkdir()
        self.config.parent.symlink_to(other)
        self.cli(*self.args, code=2)
        self.config.parent.unlink()
        self.config.parent.mkdir()
        self.config.symlink_to(other / "settings")
        self.cli(*self.args, code=2)
        self.assertFalse(self.root.exists())
        self.assertEqual([], list(other.iterdir()))

    def test_development_links_keep_a_regular_manifest(self):
        args = [*self.args, "--method", "symlink"]
        self.install(*args)
        self.assertFalse(self.config.is_symlink())
        self.assertTrue((self.root / "catch-up").is_symlink())
        self.cli(*args, "--manifest-only", "--check")

    def test_user_edit_blocks_refresh_and_rollback(self):
        tx = self.install(*self.args)
        self.config.write_text('{"custom": "do not overwrite"}')
        self.cli(*self.args, code=2)
        self.cli("--rollback", tx, code=2)
        self.assertEqual('{"custom": "do not overwrite"}', self.config.read_text())
        self.assertTrue((self.root / "catch-up").exists())

    def test_rollback_allowlist_does_not_extend_to_other_gemini_files(self):
        tx = self.install(*self.args)
        other = self.config.with_name("unrelated.json")
        other.write_bytes(self.config.read_bytes())
        other.chmod(0o600)
        result = self.injected("""
import json
folder = install.STATE / sys.argv[-1]
record = folder / 'plan.json'
plan = install.read_json(record)
plan['changes'][0]['path'] = str(install.AGY.with_name('unrelated.json'))
record.write_text(json.dumps(plan))
seal = folder / 'seal.json'
seal.write_text(json.dumps(dict(digest=install.digest(record), count=len(plan['changes']))))
""", args=["--rollback", tx])
        self.assertIn("rollback target outside", result)
        self.assertEqual(self.config.read_bytes(), other.read_bytes())
        self.assertTrue((self.root / "catch-up").exists())

    def test_racing_user_file_survives_and_packages_are_undone(self):
        self.injected("""
link = os.link
def add(src, dst, **kwargs):
    if dst == install.AGY:
        dst.write_text("another writer")
    link(src, dst, **kwargs)
os.link = add
""", args=self.args)
        self.assertEqual("another writer", self.config.read_text())
        self.assertFalse(self.root.exists())
        self.assertFalse(self.receipt.exists())

    def test_receipt_failure_undoes_manifest_refresh(self):
        self.install(*self.args)
        original = self.config.read_bytes()
        prior = self.receipt.read_bytes()
        result = self.injected("""
replace = os.replace
def fail(src, dst):
    if dst == install.RECEIPT:
        raise OSError("simulated receipt failure")
    if dst == install.AGY:
        assert dst.is_file()
    replace(src, dst)
os.replace = fail
""", args=[*self.args, "--agy-exclude", "catch-up"])
        self.assertIn("simulated receipt failure", result)
        self.assertEqual(original, self.config.read_bytes())
        self.assertEqual(prior, self.receipt.read_bytes())
        self.assertFalse(list(self.state.glob(".installed.json-*")))
        self.cli(*self.args, "--check")

    def test_edit_to_open_file_during_refresh_is_preserved(self):
        self.install(*self.args)
        result = self.injected("""
replace = os.replace
def edit(src, dst):
    if dst == install.AGY and src.name == 'new':
        with dst.open('w') as stream:
            replace(src, dst)
            stream.write('concurrent edit')
    else:
        replace(src, dst)
os.replace = edit
""", args=[*self.args, "--agy-exclude", "catch-up"])
        self.assertIn("changed during replacement", result)
        self.assertEqual("concurrent edit", self.config.read_text())


if __name__ == "__main__":
    unittest.main()
