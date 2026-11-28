"""Tests for ocx. Run with: python3 -m unittest discover -s tests

Podman is replaced by a fake script on PATH that records its arguments,
so these tests check what ocx asks Podman to do, not Podman itself.
"""

import argparse
import contextlib
import fcntl
import importlib.machinery
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
HOME = tempfile.mkdtemp(prefix="ocx-test-")
os.environ["HOME"] = HOME

loader = importlib.machinery.SourceFileLoader("ocx", str(ROOT / "ocx"))
spec = importlib.util.spec_from_loader("ocx", loader)
ocx = importlib.util.module_from_spec(spec)
loader.exec_module(ocx)

FAKE_PODMAN = """#!/bin/sh
echo "$*" >> "$FAKE_PODMAN_LOG"
case "$1 $2" in
  "container inspect") if [ -n "$FAKE_RUNNING" ] || [ -e "$FAKE_PODMAN_LOG.proxy" ]; then echo true; else echo false; fi ;;
  "container exists") [ -n "$FAKE_EXISTS" ] ;;
  "network connect") [ -z "$FAKE_CONNECT_FAIL" ] ;;
  "run -d") if [ -z "$FAKE_PROXY_EXITS" ]; then touch "$FAKE_PODMAN_LOG.proxy"; fi ;;
  "rm -f") rm -f "$FAKE_PODMAN_LOG.proxy" ;;
esac
"""


def quiet(fn, *args):
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        return fn(*args)


class Logic(unittest.TestCase):
    def tearDown(self):
        shutil.rmtree(ocx.STATE_ROOT, ignore_errors=True)

    def test_slug_is_stable_and_per_folder(self):
        a = ocx.project_slug(Path("/home/x/app"))
        self.assertEqual(a, ocx.project_slug(Path("/home/x/app")))
        self.assertNotEqual(a, ocx.project_slug(Path("/home/y/app")))
        self.assertTrue(a.startswith("app-"))

    def test_check_mount_refuses_home_and_dot_folders(self):
        home = Path(HOME).resolve()
        with self.assertRaises(SystemExit):
            quiet(ocx.check_mount, home, False)
        with self.assertRaises(SystemExit):
            quiet(ocx.check_mount, home / ".hidden" / "app", False)
        with self.assertRaises(SystemExit):
            quiet(ocx.check_mount, Path("/opt/app"), False)

    def test_check_mount_allows_project_and_force(self):
        home = Path(HOME).resolve()
        quiet(ocx.check_mount, home / "code" / "app", False)
        quiet(ocx.check_mount, Path("/opt/app"), True)

    def test_box_wraps_to_terminal_width(self):
        os.environ.update(COLUMNS="40", NO_COLOR="1")
        try:
            buf = io.StringIO()
            with contextlib.redirect_stderr(buf):
                ocx.box(["word " * 20], ocx.RED)
        finally:
            os.environ.pop("COLUMNS")
            os.environ.pop("NO_COLOR")
        lines = buf.getvalue().splitlines()
        self.assertGreater(len(lines), 3)
        self.assertTrue(all(len(line) <= 40 for line in lines), lines)

    def test_saved_unknown_profile_is_not_used(self):
        slug = ocx.project_slug(Path("/home/x/old"))
        ocx.save_profile(slug, "locked")
        args = argparse.Namespace(profile=None, dry_run=True)
        with self.assertRaises(SystemExit):
            quiet(ocx.resolve_profile, slug, args)

    def test_saved_known_profile_is_used(self):
        slug = ocx.project_slug(Path("/home/x/new"))
        ocx.save_profile(slug, "isolated")
        args = argparse.Namespace(profile=None, dry_run=True)
        self.assertEqual(quiet(ocx.resolve_profile, slug, args), "isolated")

    def test_config_reset_keeps_edits_unless_confirmed(self):
        cwd = Path("/home/x/cfg")
        copy = ocx.project_config(ocx.project_slug(cwd))
        copy.parent.mkdir(parents=True)
        copy.write_text("edited")
        args = argparse.Namespace(action="reset")
        with mock.patch("builtins.input", return_value="n"):
            quiet(ocx.config_command, args, cwd)
        self.assertEqual(copy.read_text(), "edited")
        with mock.patch("builtins.input", return_value="y"):
            quiet(ocx.config_command, args, cwd)
        self.assertEqual(copy.read_text(), ocx.config_seed().read_text())

    def test_host_config_is_the_seed_when_present(self):
        host = Path(HOME) / ".config" / "ocx" / "opencode.jsonc"
        self.assertEqual(ocx.config_seed(), ocx.TEMPLATES / "opencode.jsonc")
        host.parent.mkdir(parents=True, exist_ok=True)
        host.write_text('{"plugins": []}\n')
        try:
            self.assertEqual(ocx.config_seed(), host)
        finally:
            host.unlink()


class Podman(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="ocx-test-"))
        self.project = self.home / "app"
        self.project.mkdir()
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.log = self.home / "podman.log"
        fake = self.bin / "podman"
        fake.write_text(FAKE_PODMAN)
        fake.chmod(0o755)

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def run_ocx(self, *args, extra_env=None):
        env = dict(os.environ, HOME=str(self.home), FAKE_PODMAN_LOG=str(self.log))
        env["PATH"] = f"{self.bin}{os.pathsep}{os.environ['PATH']}"
        env.update(extra_env or {})
        return subprocess.run(
            [sys.executable, str(ROOT / "ocx"), *args],
            cwd=self.project, env=env, capture_output=True, text=True,
        )

    def run_profile(self, profile, *args, extra_env=None):
        self.run_ocx("profile", "set", profile)
        return self.run_ocx(*args, extra_env=extra_env)

    def podman_lines(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def proxy_run(self):
        return [line for line in self.podman_lines() if line.startswith("run -d --name ocx-proxy")][0]

    def test_open_command_has_no_proxy(self):
        r = self.run_profile("open", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("OCX_PROFILE=open", r.stdout)
        self.assertNotIn("ocx-isolated", r.stdout)
        self.assertNotIn("HTTPS_PROXY", r.stdout)

    def test_isolated_command_uses_network_proxy_and_managed_rules(self):
        r = self.run_profile("isolated", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--network ocx-isolated", r.stdout)
        self.assertIn("HTTPS_PROXY=http://10.250.250.2:8888", r.stdout)
        self.assertIn("/etc/opencode/opencode.json:ro,z", r.stdout)

    def test_command_is_named_for_folder(self):
        r = self.run_profile("open", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"--name ocx-{self.slug()}", r.stdout)

    def slug(self):
        return ocx.project_slug(self.project.resolve())

    def test_start_refuses_when_folder_container_exists(self):
        r = self.run_profile("open", extra_env={"FAKE_EXISTS": "1"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("ocx kill", r.stderr)
        self.assertFalse(any(line.startswith("run --rm") for line in self.podman_lines()))

    def test_container_check_runs_before_profile_lookup(self):
        r = self.run_ocx(extra_env={"FAKE_EXISTS": "1"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("already exists", r.stderr)
        self.assertNotIn("No profile set", r.stderr)

    def test_kill_removes_folder_container(self):
        r = self.run_ocx("kill", extra_env={"FAKE_EXISTS": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.podman_lines()[-1], f"rm -f ocx-{self.slug()}")

    def test_kill_without_container_does_nothing(self):
        r = self.run_ocx("kill")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(any(line.startswith("rm -f") for line in self.podman_lines()))

    def test_shell_attaches_to_running_session(self):
        r = self.run_ocx("shell", extra_env={"FAKE_RUNNING": "true"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.podman_lines()[-1].split()[:2], ["exec", "-i"])
        self.assertIn(f"ocx-{self.slug()} sh", self.podman_lines()[-1])

    def test_shell_fails_without_running_session(self):
        r = self.run_ocx("shell")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("No session running", r.stderr)

    def test_isolated_start_seeds_profile_files(self):
        r = self.run_profile("isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        profile = self.home / ".config" / "ocx" / "profiles" / "isolated"
        self.assertIn("registry", (profile / "allowlist").read_text())
        self.assertTrue((profile / "dns").exists())

    def test_existing_dns_file_is_kept(self):
        profile = self.home / ".config" / "ocx" / "profiles" / "isolated"
        profile.mkdir(parents=True)
        (profile / "dns").write_text("9.9.9.9\n")
        r = self.run_profile("isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((profile / "dns").read_text(), "9.9.9.9\n")

    def test_dns_comment_is_stripped(self):
        profile = self.home / ".config" / "ocx" / "profiles" / "isolated"
        profile.mkdir(parents=True)
        (profile / "dns").write_text("1.1.1.1  # note\n")
        r = self.run_profile("isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--dns 1.1.1.1 --read-only", self.proxy_run())

    def test_comment_only_dns_file_adds_no_dns_flag(self):
        r = self.run_profile("isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("--dns", self.proxy_run())

    def test_proxy_that_exits_at_start_is_an_error(self):
        r = self.run_profile("isolated", extra_env={"FAKE_PROXY_EXITS": "1"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Could not start proxy", r.stderr)
        self.assertFalse(any(line.startswith("network connect") for line in self.podman_lines()))

    def test_failed_connect_removes_half_started_proxy(self):
        r = self.run_profile("isolated", extra_env={"FAKE_CONNECT_FAIL": "1"})
        self.assertNotEqual(r.returncode, 0)
        lines = self.podman_lines()
        connect = next(i for i, line in enumerate(lines) if line.startswith("network connect"))
        removals = [i for i, line in enumerate(lines) if line == "rm -f ocx-proxy"]
        self.assertTrue(any(i > connect for i in removals), lines)

    def test_last_isolated_session_tears_down_proxy_and_network(self):
        r = self.run_profile("isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.podman_lines()[-2:], ["rm -f ocx-proxy", "network rm ocx-isolated"])

    def test_teardown_skipped_while_another_session_runs(self):
        self.run_ocx("profile", "set", "isolated")
        state = self.home / ".local" / "share" / "ocx"
        state.mkdir(parents=True, exist_ok=True)
        with open(state / "isolated-sessions.lock", "a") as other:
            fcntl.flock(other, fcntl.LOCK_SH)
            r = self.run_ocx()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("network rm ocx-isolated", self.podman_lines())

    def test_profile_flag_is_gone(self):
        r = self.run_ocx("--profile", "open", "--dry-run")
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
