"""Tests for ocy. Run with: python3 -m unittest discover -s tests

Podman is replaced by a fake script on PATH that records its arguments,
so these tests check what ocy asks Podman to do, not Podman itself.
The PodmanSmoke test uses real Podman and only runs with OCY_PODMAN_SMOKE=1.
"""

import argparse
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
HOME = tempfile.mkdtemp(prefix="ocy-test-")
os.environ["HOME"] = HOME

loader = importlib.machinery.SourceFileLoader("ocy", str(ROOT / "ocy"))
spec = importlib.util.spec_from_loader("ocy", loader)
ocy = importlib.util.module_from_spec(spec)
loader.exec_module(ocy)

FAKE_PODMAN = """#!/bin/sh
echo "$*" >> "$FAKE_PODMAN_LOG"
case "$1 $2" in
  "container inspect")
    case "$*" in
      *IPAddress*) [ -z "$FAKE_NO_IP" ] && echo 10.89.0.5 ;;
      *) if [ -n "$FAKE_RUNNING" ] || [ -e "$FAKE_PODMAN_LOG.proxy" ]; then echo true; else echo false; fi ;;
    esac ;;
  "container exists") [ -n "$FAKE_EXISTS" ] ;;
  "network create") [ -z "$FAKE_NET_FAIL" ] ;;
  "network connect") [ -z "$FAKE_CONNECT_FAIL" ] ;;
  "run -d") if [ -z "$FAKE_PROXY_EXITS" ]; then touch "$FAKE_PODMAN_LOG.proxy"; fi ;;
  "rm -f") rm -f "$FAKE_PODMAN_LOG.proxy" ;;
esac
"""

WORK_POLICY = """network = "isolated"
dns = ""
allowlist = ['^registry\\.npmjs\\.org$']
"""


def quiet(fn, *args):
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        return fn(*args)


class Tty(io.StringIO):
    def isatty(self):
        return True


def mounts(stdout):
    args = shlex.split(stdout)
    return [args[i + 1] for i, a in enumerate(args) if a == "-v"]


class Logic(unittest.TestCase):
    def tearDown(self):
        shutil.rmtree(ocy.CONFIG_ROOT, ignore_errors=True)
        shutil.rmtree(ocy.STATE_ROOT, ignore_errors=True)

    def test_slug_is_stable_and_per_folder(self):
        a = ocy.project_slug(Path("/home/x/app"))
        self.assertEqual(a, ocy.project_slug(Path("/home/x/app")))
        self.assertNotEqual(a, ocy.project_slug(Path("/home/y/app")))
        self.assertTrue(a.startswith("app-"))

    def test_check_mount_refuses_home_and_dot_folders(self):
        home = Path(HOME).resolve()
        with self.assertRaises(SystemExit):
            quiet(ocy.check_mount, home, False)
        with self.assertRaises(SystemExit):
            quiet(ocy.check_mount, home / ".hidden" / "app", False)
        with self.assertRaises(SystemExit):
            quiet(ocy.check_mount, Path("/opt/app"), False)

    def test_check_mount_allows_project_and_force(self):
        home = Path(HOME).resolve()
        quiet(ocy.check_mount, home / "code" / "app", False)
        quiet(ocy.check_mount, Path("/opt/app"), True)

    def test_templates_are_copied_to_presets_once(self):
        ocy.ensure_presets()
        host = ocy.PRESET_ROOT / "isolated" / "ocy.toml"
        host.write_text(WORK_POLICY)
        ocy.ensure_presets()
        self.assertEqual(host.read_text(), WORK_POLICY)

    def test_preset_is_usable_without_a_host_copy(self):
        self.assertEqual(ocy.check_preset("isolated"), ocy.TEMPLATES / "isolated")
        self.assertFalse((ocy.PRESET_ROOT / "isolated").exists())

    def test_incomplete_preset_is_refused(self):
        ocy.ensure_presets()
        (ocy.PRESET_ROOT / "open" / "managed.json").unlink()
        with self.assertRaises(SystemExit):
            quiet(ocy.check_preset, "open")

    def test_saved_unknown_preset_is_not_used(self):
        slug = ocy.project_slug(Path("/home/x/old"))
        ocy.save_preset(slug, "locked")
        args = argparse.Namespace(dry_run=True)
        with self.assertRaises(SystemExit):
            quiet(ocy.resolve_preset, slug, args)

    def test_saved_known_preset_is_used(self):
        slug = ocy.project_slug(Path("/home/x/new"))
        ocy.save_preset(slug, "open")
        args = argparse.Namespace(dry_run=True)
        self.assertEqual(quiet(ocy.resolve_preset, slug, args), "open")

    def test_print_diff_colours_a_terminal(self):
        out = Tty()
        with mock.patch.dict(os.environ), mock.patch("sys.stdout", out):
            os.environ.pop("NO_COLOR", None)
            ocy.print_diff(["--- a/ocy.toml", "+++ b/ocy.toml", "@@ -1 +1 @@", "-old", "+new", " same"])
        self.assertIn("\033[1m--- a/ocy.toml\033[0m", out.getvalue())
        self.assertIn("\033[1m+++ b/ocy.toml\033[0m", out.getvalue())
        self.assertIn("\033[1m@@ -1 +1 @@\033[0m", out.getvalue())
        self.assertIn("\033[31m-old\033[0m", out.getvalue())
        self.assertIn("\033[32m+new\033[0m", out.getvalue())
        self.assertIn(" same\n", out.getvalue())

    def test_print_diff_is_plain_without_a_terminal(self):
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            ocy.print_diff(["-old", "+new"])
        self.assertEqual(out.getvalue(), "-old\n+new\n")

    def test_header_is_bold_on_a_terminal(self):
        out = Tty()
        with mock.patch.dict(os.environ), mock.patch("sys.stdout", out):
            os.environ.pop("NO_COLOR", None)
            ocy.header("this folder")
        self.assertEqual(out.getvalue(), "\033[1mthis folder\033[0m\n")

    def test_paint_honours_no_color(self):
        with mock.patch.dict(os.environ, {"NO_COLOR": "1"}):
            self.assertEqual(ocy.paint("x", ocy.RED, Tty()), "x")
            out = Tty()
            with mock.patch("sys.stdout", out):
                ocy.header("this folder")
            self.assertEqual(out.getvalue(), "this folder\n")

    def test_interactive_start_asks_until_a_valid_preset_is_chosen(self):
        slug = ocy.project_slug(Path("/home/x/ask"))
        stdin = mock.Mock()
        stdin.isatty.return_value = True
        args = argparse.Namespace(dry_run=False)
        with mock.patch("sys.stdin", stdin), mock.patch("builtins.input", side_effect=["bogus", "isolated"]):
            chosen = quiet(ocy.resolve_preset, slug, args)
        self.assertEqual(chosen, "isolated")
        self.assertEqual(ocy.read_preset(slug), "isolated")

    def test_policy_is_read_and_validated(self):
        path = Path(HOME) / "ocy.toml"
        path.write_text(WORK_POLICY)
        policy = quiet(ocy.read_policy, path)
        self.assertEqual(policy["network"], "isolated")
        self.assertEqual(policy["allowlist"], ["^registry\\.npmjs\\.org$"])
        self.assertEqual(policy["forward"], [])

    def test_allowlist_host_allows_any_port(self):
        path = Path(HOME) / "ocy.toml"
        path.write_text("network = \"isolated\"\nallowlist = ['^example\\.com$']\n")
        policy = quiet(ocy.read_policy, path)
        self.assertEqual(policy["filter"], [
            r"^(example\.com)(:[0-9]+)?$",
            r"^http://(example\.com)(:[0-9]+)?([/?].*)?$",
        ])

    def test_allowlist_port_is_enforced(self):
        path = Path(HOME) / "ocy.toml"
        path.write_text("network = \"isolated\"\nallowlist = ['^example\\.com:8080$']\n")
        policy = quiet(ocy.read_policy, path)
        self.assertEqual(policy["filter"], [
            r"^(example\.com):8080$",
            r"^http://(example\.com):8080([/?].*)?$",
        ])

    def test_allowlist_filter_matches_plain_http_urls(self):
        path = Path(HOME) / "ocy.toml"
        path.write_text("network = \"isolated\"\nallowlist = ['^example\\.com:8080$']\n")
        policy = quiet(ocy.read_policy, path)
        self.assertTrue(re.search(policy["filter"][1], "http://example.com:8080/sse"))
        self.assertFalse(re.search(policy["filter"][1], "http://example.com:8081/sse"))

    def test_forward_is_parsed(self):
        path = Path(HOME) / "ocy.toml"
        path.write_text('network = "isolated"\nallowlist = []\nforward = ["9876:host.containers.internal:9876"]\n')
        policy = quiet(ocy.read_policy, path)
        self.assertEqual(policy["forward"], [(9876, "host.containers.internal", 9876)])

    def test_upstream_is_parsed_and_needs_proxy(self):
        path = Path(HOME) / "ocy.toml"
        path.write_text(
            'network = "open"\n'
            "allowlist = []\n"
            "[upstream]\n"
            'type = "socks5"\n'
            'host = "host.containers.internal"\n'
            "port = 1080\n"
            'no_upstream = ["llm.internal.example", "10.0.0.0/8"]\n'
        )
        policy = quiet(ocy.read_policy, path)
        self.assertEqual(policy["upstream"]["type"], "socks5")
        self.assertEqual(policy["upstream"]["host"], "host.containers.internal")
        self.assertEqual(policy["upstream"]["port"], 1080)
        self.assertEqual(policy["upstream"]["no_upstream"], ["llm.internal.example", "10.0.0.0/8"])
        self.assertTrue(ocy.needs_proxy(policy))
        self.assertEqual(policy["filter"][0], r"^(.*)(:[0-9]+)?$")

    def test_open_without_upstream_does_not_need_proxy(self):
        path = Path(HOME) / "ocy.toml"
        path.write_text('network = "open"\nallowlist = []\n')
        policy = quiet(ocy.read_policy, path)
        self.assertIsNone(policy["upstream"])
        self.assertFalse(ocy.needs_proxy(policy))

    def test_isolated_with_upstream_keeps_its_allowlist(self):
        path = Path(HOME) / "ocy.toml"
        path.write_text(
            'network = "isolated"\n'
            "allowlist = ['^example\\.com$']\n"
            "[upstream]\n"
            'type = "socks5"\nhost = "h"\nport = 1080\n'
        )
        policy = quiet(ocy.read_policy, path)
        self.assertTrue(ocy.needs_proxy(policy))
        self.assertEqual(policy["filter"][0], r"^(example\.com)(:[0-9]+)?$")

    def test_upstream_config_renders_auth_and_exceptions(self):
        upstream = {
            "type": "http", "host": "proxy.example", "port": 3128,
            "user": "alice", "password": "secret",
            "no_upstream": ["llm.internal.example", "10.0.0.0/8"],
        }
        self.assertEqual(
            ocy.upstream_config(upstream),
            'upstream http alice:secret@proxy.example:3128\n'
            'upstream none "llm.internal.example"\n'
            'upstream none "10.0.0.0/8"\n',
        )

    def test_write_proxy_config_writes_and_removes_the_file(self):
        path = Path(HOME) / "ocy.toml"
        path.write_text(
            'network = "open"\n'
            "allowlist = []\n"
            "[upstream]\n"
            'type = "socks5"\n'
            'host = "host.containers.internal"\n'
            "port = 1080\n"
            'no_upstream = ["llm.internal.example"]\n'
        )
        policy = quiet(ocy.read_policy, path)
        slug = ocy.project_slug(Path("/home/x/proxy-config"))
        ocy.settings_dir(slug).mkdir(parents=True)
        conf = ocy.write_proxy_config(slug, policy)
        self.assertEqual(conf, ocy.proxy_config_path(slug))
        text = conf.read_text()
        self.assertIn("upstream socks5 host.containers.internal:1080", text)
        self.assertIn('upstream none "llm.internal.example"', text)
        self.assertEqual(conf.stat().st_mode & 0o777, 0o600)
        policy["upstream"] = None
        self.assertIsNone(ocy.write_proxy_config(slug, policy))
        self.assertFalse(conf.exists())

    def test_forward_with_upstream_adds_no_upstream(self):
        path = Path(HOME) / "ocy.toml"
        path.write_text(
            'network = "open"\nallowlist = []\n'
            'forward = ["9876:host.containers.internal:9876"]\n'
            "[upstream]\n"
            'type = "socks5"\nhost = "host.containers.internal"\nport = 1080\n'
        )
        policy = quiet(ocy.read_policy, path)
        self.assertEqual(policy["upstream"]["no_upstream"], ["host.containers.internal"])

    def test_invalid_upstream_fails_closed(self):
        path = Path(HOME) / "ocy.toml"
        bad = [
            'network = "open"\nallowlist = []\nupstream = "socks5://host:1080"\n',
            'network = "open"\nallowlist = []\n[upstream]\ntype = "https"\nhost = "h"\nport = 1\n',
            'network = "open"\nallowlist = []\n[upstream]\ntype = "socks5"\nport = 1080\n',
            'network = "open"\nallowlist = []\n[upstream]\ntype = "socks5"\nhost = "h"\n',
            'network = "open"\nallowlist = []\n[upstream]\ntype = "socks5"\nhost = "h"\nport = 0\n',
            'network = "open"\nallowlist = []\n[upstream]\ntype = "socks5"\nhost = "h"\nport = 65536\n',
            'network = "open"\nallowlist = []\n[upstream]\ntype = "socks5"\nhost = "h h"\nport = 1080\n',
            'network = "open"\nallowlist = []\n[upstream]\ntype = "socks5"\nhost = "h"\nport = 1080\nuser = "u"\n',
            'network = "open"\nallowlist = []\n[upstream]\ntype = "socks4"\nhost = "h"\nport = 1080\nuser = "u"\npassword = "p"\n',
            'network = "open"\nallowlist = []\n[upstream]\ntype = "socks5"\nhost = "h"\nport = 1080\nno_upstream = ["^internal$"]\n',
            'network = "open"\nallowlist = []\n[upstream]\ntype = "socks5"\nhost = "h"\nport = 1080\nno_upstream = ["a b"]\n',
            'network = "open"\nallowlist = []\n[upstream]\ntype = "socks5"\nhost = "h"\nport = 1080\nno_upstream = ["host/path"]\n',
            'network = "open"\nallowlist = []\n[upstream]\ntype = "socks5"\nhost = "h"\nport = 1080\nextra = 1\n',
        ]
        for text in bad:
            path.write_text(text)
            with self.subTest(text=text), self.assertRaises(SystemExit):
                quiet(ocy.read_policy, path)

    def test_invalid_forward_fails_closed(self):
        path = Path(HOME) / "ocy.toml"
        bad = [
            'network = "isolated"\nallowlist = []\nforward = "9876:host:9876"\n',
            'network = "isolated"\nallowlist = []\nforward = ["9876:host"]\n',
            'network = "isolated"\nallowlist = []\nforward = ["0:host:9876"]\n',
            'network = "isolated"\nallowlist = []\nforward = ["9876:host:65536"]\n',
            'network = "isolated"\nallowlist = []\nforward = ["9876:ho st:9876"]\n',
            'network = "isolated"\nallowlist = []\nforward = ["9876:host:9876", "9876:other:9876"]\n',
            'network = "open"\nallowlist = []\nforward = ["9876:host:9876"]\n',
        ]
        for text in bad:
            path.write_text(text)
            with self.subTest(text=text), self.assertRaises(SystemExit):
                quiet(ocy.read_policy, path)

    def test_invalid_allowlist_ports_fail_closed(self):
        path = Path(HOME) / "ocy.toml"
        bad = [
            "network = \"isolated\"\nallowlist = ['^example\\.com:0$']\n",
            "network = \"isolated\"\nallowlist = ['^example\\.com:65536$']\n",
            "network = \"isolated\"\nallowlist = ['^example\\.com:abc$']\n",
            "network = \"isolated\"\nallowlist = ['^example\\.com(:443)?$']\n",
        ]
        for text in bad:
            path.write_text(text)
            with self.subTest(text=text), self.assertRaises(SystemExit):
                quiet(ocy.read_policy, path)

    def test_invalid_policy_fails_closed(self):
        path = Path(HOME) / "ocy.toml"
        bad = [
            'network = "isolatd"\nallowlist = []\n',
            'network = "open"\n',
            'network = "open"\nallowlist = []\ndns = "not-an-ip"\n',
            'network = "open"\nallowlist = [1]\n',
            'network = "open"\nallowlist = [\n',
            'network = "open"\nallowlist = ["npmjs"]\n',
            'network = "open"\nallowlist = ["^[a$"]\n',
        ]
        for text in bad:
            path.write_text(text)
            with self.subTest(text=text), self.assertRaises(SystemExit):
                quiet(ocy.read_policy, path)

    def test_policy_and_guardrails_live_outside_home(self):
        self.assertFalse(ocy.PRESET_FILES["ocy.toml"].startswith("home"))
        self.assertFalse(ocy.PRESET_FILES["managed.json"].startswith("home"))

    def test_env_file_is_optional(self):
        path = Path(HOME) / "env-missing"
        with mock.patch.object(ocy, "ENV_FILE", path):
            self.assertEqual(ocy.env_file_args(), [])

    def test_env_file_is_passed_and_bad_permissions_warn(self):
        path = Path(HOME) / "env-test"
        path.write_text("OCY_TEST_API_KEY=secret\n")
        path.chmod(0o600)
        with mock.patch.object(ocy, "ENV_FILE", path):
            self.assertEqual(ocy.env_file_args(), ["--env-file", str(path)])
        path.chmod(0o644)
        err = io.StringIO()
        with mock.patch.object(ocy, "ENV_FILE", path), contextlib.redirect_stderr(err):
            self.assertEqual(ocy.env_file_args(), ["--env-file", str(path)])
        self.assertIn("chmod 600", err.getvalue())

    def test_preset_is_copied_into_folder_once(self):
        ocy.ensure_presets()
        preset = ocy.PRESET_ROOT / "open"
        slug = ocy.project_slug(Path("/home/x/copy"))
        ocy.copy_preset(slug, preset)
        target = ocy.settings_opencode_json(slug)
        target.write_text("edited")
        ocy.copy_preset(slug, preset)
        self.assertEqual(target.read_text(), "edited")
        ocy.copy_preset(slug, preset, overwrite=True)
        self.assertEqual(target.read_text(), (preset / "opencode.jsonc").read_text())

    def test_preset_copy_refuses_a_dangling_symlinked_target(self):
        ocy.ensure_presets()
        slug = ocy.project_slug(Path("/home/x/link-file"))
        outside = Path(HOME) / "outside-missing"
        target = ocy.settings_opencode_json(slug)
        target.parent.mkdir(parents=True)
        target.symlink_to(outside)
        with self.assertRaises(SystemExit):
            quiet(ocy.copy_preset, slug, ocy.PRESET_ROOT / "open")
        self.assertFalse(outside.exists())

    def test_preset_reset_refuses_a_symlinked_target(self):
        ocy.ensure_presets()
        slug = ocy.project_slug(Path("/home/x/link-reset"))
        outside = Path(HOME) / "outside-file"
        outside.write_text("keep")
        target = ocy.settings_opencode_json(slug)
        target.parent.mkdir(parents=True)
        target.symlink_to(outside)
        with self.assertRaises(SystemExit):
            quiet(ocy.copy_preset, slug, ocy.PRESET_ROOT / "open", True)
        self.assertEqual(outside.read_text(), "keep")

    def test_preset_copy_refuses_a_symlinked_directory(self):
        ocy.ensure_presets()
        slug = ocy.project_slug(Path("/home/x/link-dir"))
        outside = Path(HOME) / "outside-dir"
        outside.mkdir()
        link = ocy.settings_dir(slug) / "home/.config/opencode"
        link.parent.mkdir(parents=True)
        link.symlink_to(outside)
        with self.assertRaises(SystemExit):
            quiet(ocy.copy_preset, slug, ocy.PRESET_ROOT / "open")
        self.assertEqual(list(outside.iterdir()), [])

    def test_lock_stops_a_second_start_in_the_same_folder(self):
        slug = ocy.project_slug(Path("/home/x/lock"))
        first = ocy.project_lock(slug)
        try:
            with self.assertRaises(SystemExit):
                quiet(ocy.project_lock, slug)
        finally:
            first.close()

    def test_settings_reset_shows_diff_and_keeps_edits_unless_confirmed(self):
        cwd = Path("/home/x/cfg")
        slug = ocy.project_slug(cwd)
        ocy.save_preset(slug, "open")
        ocy.copy_preset(slug, ocy.TEMPLATES / "open")
        copy = ocy.settings_opencode_json(slug)
        copy.write_text("edited")
        self.assertTrue(ocy.settings_changes(slug, ocy.TEMPLATES / "open"))
        args = argparse.Namespace(action="reset")
        with mock.patch("builtins.input", return_value="n"):
            quiet(ocy.settings_command, args, cwd)
        self.assertEqual(copy.read_text(), "edited")
        with mock.patch("builtins.input", return_value="y"):
            quiet(ocy.settings_command, args, cwd)
        self.assertEqual(copy.read_text(), (ocy.TEMPLATES / "open" / "opencode.jsonc").read_text())
        self.assertEqual(ocy.settings_changes(slug, ocy.TEMPLATES / "open"), [])


class Shipped(unittest.TestCase):
    def test_home_is_open_and_work_is_isolated(self):
        self.assertEqual(ocy.read_policy(ocy.TEMPLATES / "open" / "ocy.toml")["network"], "open")
        self.assertEqual(ocy.read_policy(ocy.TEMPLATES / "isolated" / "ocy.toml")["network"], "isolated")
        routed = ocy.read_policy(ocy.TEMPLATES / "routed" / "ocy.toml")
        self.assertEqual(routed["network"], "open")
        self.assertEqual(routed["upstream"]["type"], "socks5")

    def test_templates_are_complete_and_parse(self):
        for name in ("open", "isolated", "routed"):
            preset = ocy.TEMPLATES / name
            for f in ocy.PRESET_FILES:
                self.assertTrue((preset / f).is_file(), f"{name}/{f}")
            for f in ("opencode.jsonc", "cli.json", "managed.json"):
                json.loads((preset / f).read_text())

    def test_shared_guardrails_are_the_same_in_every_preset(self):
        home = json.loads((ocy.TEMPLATES / "open" / "managed.json").read_text())
        work = json.loads((ocy.TEMPLATES / "isolated" / "managed.json").read_text())
        self.assertEqual(home["update"], work["update"])
        self.assertEqual(
            [p for p in home["permissions"] if p["action"] == "shell"],
            [p for p in work["permissions"] if p["action"] == "shell"],
        )
        self.assertEqual(
            [p for p in home["policies"] if p["action"] == "tool.use"],
            [p for p in work["policies"] if p["action"] == "tool.use"],
        )

    def test_work_preset_blocks_remote_access_and_web_tools(self):
        managed = json.loads((ocy.TEMPLATES / "isolated" / "managed.json").read_text())
        self.assertIs(managed["websearch"], False)
        self.assertIn({"action": "webfetch", "resource": "*", "effect": "deny"}, managed["permissions"])
        self.assertIn(
            {"action": "experimental.server.pair", "resource": "*", "effect": "deny"},
            managed["policies"],
        )

    def test_managed_preset_denies_git_push(self):
        managed = json.loads((ocy.TEMPLATES / "open" / "managed.json").read_text())
        self.assertIn({"action": "tool.use", "resource": "shell:git push *", "effect": "deny"}, managed["policies"])

    def test_proxy_filters_host_port(self):
        conf = (ocy.IMAGES / "proxy" / "tinyproxy.conf").read_text().splitlines()
        for line in ("FilterDefaultDeny Yes", "FilterURLs On", "FilterExtended Yes", 'Filter "/etc/tinyproxy/allowlist"'):
            self.assertIn(line, conf)
        self.assertFalse(any(line.startswith("ConnectPort") for line in conf))


class Podman(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="ocy-test-"))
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

    def run_ocy(self, *args, extra_env=None, stdin="", cwd=None):
        env = dict(os.environ, HOME=str(self.home), FAKE_PODMAN_LOG=str(self.log))
        env["PATH"] = f"{self.bin}{os.pathsep}{os.environ['PATH']}"
        env.update(extra_env or {})
        return subprocess.run(
            [sys.executable, str(ROOT / "ocy"), *args],
            cwd=cwd or self.project, env=env, capture_output=True, text=True, input=stdin,
        )

    def run_preset(self, preset, *args, extra_env=None):
        self.run_ocy("preset", "set", preset)
        return self.run_ocy(*args, extra_env=extra_env)

    def podman_lines(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def proxy_run(self):
        return [line for line in self.podman_lines() if line.startswith("run -d --name ocy-")][-1]

    def slug(self, project=None):
        return ocy.project_slug((project or self.project).resolve())

    def folder(self):
        return self.home / ".local" / "share" / "ocy" / self.slug()

    def set_policy(self, text):
        (self.folder() / "ocy.toml").write_text(text)

    def test_open_command_has_no_proxy(self):
        r = self.run_preset("open", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("OCY_PRESET=open", r.stdout)
        self.assertIn(ocy.opencode_image(False), r.stdout)
        self.assertNotIn("ocy-" + self.slug() + "-proxy", r.stdout)
        self.assertNotIn("HTTPS_PROXY", r.stdout)

    def test_default_command_stays_hardened(self):
        r = self.run_preset("open", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--cap-drop=ALL --security-opt=no-new-privileges", r.stdout)
        self.assertNotIn("--cap-add", r.stdout)
        self.assertNotIn("--userns", r.stdout)
        self.assertNotIn("--user ", r.stdout)
        self.assertNotIn("seccomp=unconfined", r.stdout)
        self.assertNotIn("label=disable", r.stdout)
        self.assertNotIn("unmask=", r.stdout)

    def test_nested_command_keeps_outer_boundary_and_enables_podman(self):
        r = self.run_preset("isolated", "--dry-run", "-N")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--user 1000:1000", r.stdout)
        self.assertIn("--userns keep-id:uid=1000,gid=1000", r.stdout)
        self.assertIn("--read-only --cap-drop=ALL --cap-add=SETUID --cap-add=SETGID", r.stdout)
        self.assertIn("--security-opt=label=disable", r.stdout)
        self.assertIn("--security-opt=seccomp=unconfined", r.stdout)
        self.assertIn("--security-opt=unmask=/proc/*", shlex.split(r.stdout))
        self.assertNotIn("no-new-privileges", r.stdout)
        self.assertIn("HOME=/root", r.stdout)
        self.assertIn("USER=agent", r.stdout)
        self.assertIn(f"--network ocy-{self.slug()}", r.stdout)
        self.assertIn("HTTPS_PROXY=http://PROXY_IP:8888", r.stdout)
        self.assertIn(ocy.opencode_image(True), r.stdout)
        self.assertNotIn("-N", shlex.split(r.stdout))

    def test_long_nested_flag_is_not_passed_to_opencode(self):
        r = self.run_preset("open", "--dry-run", "--nested-containers")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--cap-add=SETUID", r.stdout)
        self.assertEqual(shlex.split(r.stdout)[-1], ocy.opencode_image(True))

    def test_nested_image_build_requests_podman(self):
        run = mock.Mock(side_effect=[mock.Mock(returncode=1), mock.Mock(returncode=0)])
        with mock.patch.object(ocy.subprocess, "run", run):
            quiet(ocy.ensure_image, True)
        build = run.call_args_list[1][0][0]
        self.assertIn("NESTED_CONTAINERS=1", build)
        self.assertIn(ocy.opencode_image(True), build)

    def test_podman_args_are_passed_to_podman_before_the_image(self):
        r = self.run_preset(
            "open", "--dry-run",
            "--podman-arg=--device=/dev/kvm --group-add=keep-groups",
            "--podman-arg=--device=/dev/bus/usb",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        cmd = shlex.split(r.stdout)
        i = cmd.index("--device=/dev/kvm")
        self.assertEqual(cmd[i:i + 3], ["--device=/dev/kvm", "--group-add=keep-groups", "--device=/dev/bus/usb"])
        self.assertEqual(cmd[-1], ocy.opencode_image(False))

    def test_podman_args_stay_out_of_opencode_args(self):
        r = self.run_preset("open", "--dry-run", "--podman-arg=--device=/dev/kvm", "--", "-c")
        self.assertEqual(r.returncode, 0, r.stderr)
        cmd = shlex.split(r.stdout)
        self.assertLess(cmd.index("--device=/dev/kvm"), cmd.index(ocy.opencode_image(False)))
        self.assertEqual(cmd[-1], "-c")

    def test_podman_arg_is_rejected_with_a_subcommand(self):
        r = self.run_ocy("--podman-arg=--device=/dev/kvm", "shell")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("only works with plain ocy", r.stderr)
        self.assertEqual(self.podman_lines(), [])

    def test_isolated_command_uses_network_and_managed_rules(self):
        r = self.run_preset("isolated", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"--network ocy-{self.slug()}", r.stdout)
        self.assertIn("HTTPS_PROXY=http://PROXY_IP:8888", r.stdout)
        self.assertIn("HTTP_PROXY=http://PROXY_IP:8888", r.stdout)
        self.assertIn("/etc/opencode/opencode.json:ro,z", r.stdout)

    def test_routed_preset_dry_run_uses_proxy(self):
        r = self.run_preset("routed", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"--network ocy-{self.slug()}", r.stdout)
        self.assertIn("HTTPS_PROXY=http://PROXY_IP:8888", r.stdout)

    def test_forward_wraps_the_entrypoint(self):
        self.run_preset("isolated")
        self.set_policy(
            'network = "isolated"\n'
            "allowlist = ['^host\\\\.containers\\\\.internal:9876$']\n"
            'forward = ["9876:host.containers.internal:9876"]\n'
        )
        r = self.run_ocy("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--entrypoint /bin/sh", r.stdout)
        self.assertIn(
            "socat TCP-LISTEN:9876,bind=127.0.0.1,fork,reuseaddr "
            "PROXY:PROXY_IP:host.containers.internal:9876,proxyport=8888",
            r.stdout,
        )
        self.assertIn('exec "$0"', r.stdout)

    def test_preset_without_forward_keeps_the_opencode_entrypoint(self):
        r = self.run_preset("open", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--entrypoint /usr/local/bin/opencode", r.stdout)
        self.assertNotIn("socat", r.stdout)

    def test_unknown_flags_before_double_dash_are_rejected(self):
        for args in (("-c",), ("-s", "ses_4f2a1c"), ("-N", "-c")):
            r = self.run_preset("open", *args)
            self.assertNotEqual(r.returncode, 0, args)
            self.assertIn("put OpenCode options after '--'", r.stderr)
        self.assertEqual(self.podman_lines(), [])

    def test_flags_with_values_are_passed_to_opencode_after_double_dash(self):
        r = self.run_preset("open", "--dry-run", "--", "-s", "ses_4f2a1c")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(shlex.split(r.stdout)[-2:], ["-s", "ses_4f2a1c"])

    def test_double_dash_passes_everything_after_it(self):
        r = self.run_preset("open", "--dry-run", "--", "-c", "--auto")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(shlex.split(r.stdout)[-2:], ["-c", "--auto"])

    def test_duplicate_ocy_flags_after_double_dash_go_to_opencode(self):
        r = self.run_preset("open", "--dry-run", "--", "-N", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(shlex.split(r.stdout)[-2:], ["-N", "--dry-run"])
        self.assertNotIn("--userns", r.stdout)

    def test_passthrough_reaches_the_forward_wrapper(self):
        self.run_preset("isolated")
        self.set_policy(
            'network = "isolated"\n'
            "allowlist = ['^host\\\\.containers\\\\.internal:9876$']\n"
            'forward = ["9876:host.containers.internal:9876"]\n'
        )
        r = self.run_ocy("--dry-run", "--", "-c")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('exec "$0" "$@"', r.stdout)
        self.assertEqual(shlex.split(r.stdout)[-2:], ["/usr/local/bin/opencode", "-c"])

    def test_passthrough_is_rejected_with_a_subcommand(self):
        r = self.run_ocy("shell", "-c")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("-c", r.stderr)
        r = self.run_ocy("kill", "--", "-c")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("-c", r.stderr)
        self.assertEqual(self.podman_lines(), [])

    def test_a_bare_word_is_not_passed_to_opencode(self):
        r = self.run_ocy("--dry-run", "app")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("invalid choice: 'app'", r.stderr)
        self.assertEqual(self.podman_lines(), [])

    def test_agent_mounts_only_workspace_home_and_managed(self):
        r = self.run_preset("open", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(mounts(r.stdout), [
            f"{self.project.resolve()}:/workspace:z",
            f"{self.folder()}/home:/root:z",
            f"{self.folder()}/managed.json:/etc/opencode/opencode.json:ro,z",
        ])

    def test_env_file_is_forwarded_without_its_values(self):
        config = self.home / ".config" / "ocy"
        config.mkdir(parents=True)
        env = config / "env"
        env.write_text("OCY_TEST_API_KEY=supersecret\nOPENCODE_DISABLE_MODELS_FETCH=1\n")
        env.chmod(0o600)
        r = self.run_preset("open", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"--env-file {env}", r.stdout)
        self.assertNotIn("supersecret", r.stdout)
        self.assertNotIn("OPENCODE_DISABLE_MODELS_FETCH=1", r.stdout)

    def test_proxy_env_overrides_the_env_file(self):
        config = self.home / ".config" / "ocy"
        config.mkdir(parents=True)
        env = config / "env"
        env.write_text("HTTPS_PROXY=http://ignored:1\n")
        env.chmod(0o600)
        r = self.run_preset("isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        agent = [line for line in self.podman_lines() if line.startswith("run --rm")][0]
        self.assertLess(agent.index("--env-file"), agent.index("HTTPS_PROXY"))

    def test_dry_run_uses_the_folder_policy_once_it_exists(self):
        self.run_preset("isolated")
        self.set_policy('network = "open"\nallowlist = []\n')
        r = self.run_ocy("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("HTTPS_PROXY", r.stdout)
        self.assertNotIn(f"--network ocy-{self.slug()} ", r.stdout)

    def test_start_warns_when_the_folder_policy_differs_from_the_preset(self):
        self.run_preset("open")
        self.run_ocy("preset", "set", "isolated")
        r = self.run_ocy()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Project settings use network open, but preset isolated does not", r.stderr)

    def test_dry_run_writes_nothing_to_host(self):
        r = self.run_ocy("--dry-run")
        self.assertNotEqual(r.returncode, 0)
        state = self.home / ".local" / "share" / "ocy"
        state.mkdir(parents=True)
        (state / f"{self.slug()}.preset").write_text("open\n")
        r = self.run_ocy("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.home / ".config").exists())
        self.assertFalse(self.folder().exists())

    def test_command_is_named_for_folder(self):
        r = self.run_preset("open", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"--name ocy-{self.slug()}", r.stdout)

    def test_start_refuses_when_folder_container_exists(self):
        r = self.run_preset("open", extra_env={"FAKE_EXISTS": "1"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("ocy kill", r.stderr)
        self.assertFalse(any(line.startswith("run --rm") for line in self.podman_lines()))

    def test_container_check_runs_before_preset_lookup(self):
        r = self.run_ocy(extra_env={"FAKE_EXISTS": "1"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("already exists", r.stderr)
        self.assertNotIn("No preset set", r.stderr)

    def test_kill_removes_folder_container_and_isolation(self):
        r = self.run_ocy("kill", extra_env={"FAKE_EXISTS": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = self.podman_lines()
        self.assertIn(f"rm -f ocy-{self.slug()}", lines)
        self.assertIn(f"network rm ocy-{self.slug()}", lines)

    def test_kill_without_container_only_clears_isolation(self):
        r = self.run_ocy("kill")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(f"rm -f ocy-{self.slug()}", self.podman_lines())
        self.assertIn(f"rm -f ocy-{self.slug()}-proxy", self.podman_lines())

    def test_forget_deletes_folder_state_and_keeps_the_project(self):
        self.run_preset("open")
        keep = self.project / "keep.txt"
        keep.write_text("mine\n")
        (self.folder() / "home" / "session.db").write_text("x")
        r = self.run_ocy("forget", stdin="y\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Forgot this folder", r.stderr)
        self.assertIn("as if it was never an ocy project", r.stdout)
        self.assertFalse(self.folder().exists())
        self.assertFalse((self.home / ".local/share/ocy" / f"{self.slug()}.preset").exists())
        self.assertFalse((self.home / ".local/share/ocy" / f"{self.slug()}.lock").exists())
        self.assertEqual(keep.read_text(), "mine\n")
        self.assertTrue((self.home / ".config/ocy/presets/open").is_dir())

    def test_forget_cancels_without_confirmation(self):
        self.run_preset("open")
        for stdin in ("n\n", ""):
            r = self.run_ocy("forget", stdin=stdin)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Cancelled", r.stderr)
            self.assertTrue(self.folder().exists())
            self.assertTrue((self.home / ".local/share/ocy" / f"{self.slug()}.preset").exists())

    def test_forget_refuses_a_session_that_is_still_attached(self):
        self.run_preset("open")
        r = self.run_ocy("forget", stdin="y\n", extra_env={"FAKE_EXISTS": "1", "FAKE_RUNNING": "1"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("ocy kill", r.stderr)
        self.assertTrue(self.folder().exists())
        self.assertNotIn(f"rm -f ocy-{self.slug()}", self.podman_lines())

    def test_forget_removes_a_leftover_container_and_isolation(self):
        self.run_preset("open")
        r = self.run_ocy("forget", stdin="y\n", extra_env={"FAKE_EXISTS": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = self.podman_lines()
        self.assertIn(f"rm -f ocy-{self.slug()}", lines)
        self.assertIn(f"rm -f ocy-{self.slug()}-proxy", lines)
        self.assertIn(f"network rm ocy-{self.slug()}", lines)
        self.assertFalse(self.folder().exists())

    def test_forget_without_state_creates_nothing(self):
        r = self.run_ocy("forget")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Nothing to forget", r.stderr)
        self.assertFalse((self.home / ".local/share/ocy").exists())
        self.assertEqual(self.podman_lines(), [])

    def test_start_after_forget_asks_for_a_preset_again(self):
        self.run_preset("open")
        self.run_ocy("forget", stdin="y\n")
        r = self.run_ocy()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("No preset set for this folder", r.stderr)
        self.run_preset("open")
        r = self.run_ocy()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.folder() / "home" / ".config" / "opencode" / "opencode.json").is_file())

    def test_forget_refuses_a_symlinked_settings_dir(self):
        self.run_ocy("preset", "set", "open")
        target = self.home / "elsewhere"
        target.mkdir()
        link = self.home / ".local/share/ocy" / self.slug()
        link.symlink_to(target)
        r = self.run_ocy("forget", stdin="y\n")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("symlink", r.stderr)
        self.assertTrue(target.exists())
        self.assertTrue(link.is_symlink())

    def test_shell_attaches_to_running_session(self):
        self.run_preset("open")
        r = self.run_ocy("shell", extra_env={"FAKE_RUNNING": "true"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.podman_lines()[-1].split()[:2], ["exec", "-i"])
        self.assertIn(f"ocy-{self.slug()} sh", self.podman_lines()[-1])

    def test_shell_fails_without_running_session(self):
        r = self.run_ocy("shell")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("No session running", r.stderr)

    def test_first_start_copies_preset_into_folder(self):
        r = self.run_preset("isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.folder() / "home/.config/opencode/opencode.json").exists())
        self.assertTrue((self.folder() / "home/.config/opencode/cli.json").exists())
        self.assertTrue((self.folder() / "managed.json").exists())
        allowlist = (self.folder() / "allowlist").read_text()
        for host in ("registry\\.npmjs\\.org", "pypi\\.org", "files\\.pythonhosted\\.org"):
            self.assertIn(rf"^({host})(:[0-9]+)?$" + "\n", allowlist)
            self.assertIn(rf"^http://({host})(:[0-9]+)?([/?].*)?$" + "\n", allowlist)

    def test_first_start_creates_host_presets_from_repo(self):
        r = self.run_preset("isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.home / ".config" / "ocy" / "presets" / "isolated" / "ocy.toml").exists())

    def test_existing_folder_copy_is_kept_on_start(self):
        self.run_preset("open")
        copy = self.folder() / "home/.config/opencode/opencode.json"
        copy.write_text("edited")
        r = self.run_ocy()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(copy.read_text(), "edited")

    def test_deleted_settings_file_is_not_restored_on_start(self):
        self.run_preset("isolated")
        (self.folder() / "ocy.toml").unlink()
        r = self.run_ocy()
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((self.folder() / "ocy.toml").exists())

    def test_settings_are_copied_again_only_when_none_exist(self):
        self.run_preset("isolated")
        shutil.rmtree(self.folder())
        r = self.run_ocy()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.folder() / "ocy.toml").exists())
        self.assertTrue((self.folder() / "managed.json").exists())

    def test_folder_policy_is_used_not_the_preset(self):
        self.run_preset("isolated")
        self.set_policy('network = "open"\nallowlist = []\n')
        self.log.unlink()
        r = self.run_ocy()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(any(line.startswith("run -d") for line in self.podman_lines()))

    def test_invalid_folder_policy_refuses_to_start(self):
        self.run_preset("isolated")
        self.set_policy('network = "isolatd"\nallowlist = []\n')
        self.log.unlink()
        r = self.run_ocy()
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(any(line.startswith("run --rm") for line in self.podman_lines()))

    def test_bad_policy_stops_before_image_build(self):
        self.run_preset("isolated")
        self.set_policy('network = "isolatd"\nallowlist = []\n')
        self.log.unlink()
        self.run_ocy()
        self.assertFalse(any(line.startswith("image ") for line in self.podman_lines()))

    def test_dns_from_policy_is_used(self):
        self.run_preset("isolated")
        self.set_policy('network = "isolated"\ndns = "1.1.1.1"\nallowlist = []\n')
        r = self.run_ocy()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--dns 1.1.1.1 --read-only", self.proxy_run())

    def test_empty_dns_adds_no_dns_flag(self):
        r = self.run_preset("isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("--dns", self.proxy_run())

    def test_proxy_is_hardened(self):
        r = self.run_preset("isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--read-only --cap-drop=ALL --security-opt=no-new-privileges", self.proxy_run())

    def test_proxy_gets_its_own_internal_network(self):
        r = self.run_preset("isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"network create --internal --disable-dns ocy-{self.slug()}", self.podman_lines())
        self.assertIn(f"network connect ocy-{self.slug()} ocy-{self.slug()}-proxy", self.podman_lines())
        self.assertNotIn("--subnet", " ".join(self.podman_lines()))

    def test_two_folders_get_separate_isolation(self):
        other = self.home / "other"
        other.mkdir()
        self.assertEqual(self.run_preset("isolated").returncode, 0)
        self.run_ocy("preset", "set", "isolated", cwd=other)
        r = self.run_ocy(cwd=other)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = self.podman_lines()
        self.assertIn(f"network create --internal --disable-dns ocy-{self.slug()}", lines)
        self.assertIn(f"network create --internal --disable-dns ocy-{self.slug(other)}", lines)

    def test_agent_uses_proxy_address_found_at_start(self):
        r = self.run_preset("isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        agent = [line for line in self.podman_lines() if line.startswith("run --rm")][0]
        self.assertIn("HTTPS_PROXY=http://10.89.0.5:8888", agent)

    def test_missing_proxy_address_tears_down(self):
        r = self.run_preset("isolated", extra_env={"FAKE_NO_IP": "1"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Could not find the address", r.stderr)
        self.assertEqual(self.podman_lines()[-2:], [f"rm -f ocy-{self.slug()}-proxy", f"network rm ocy-{self.slug()}"])
        self.assertFalse(any(line.startswith("run --rm") for line in self.podman_lines()))

    def test_network_create_failure_starts_no_proxy(self):
        r = self.run_preset("isolated", extra_env={"FAKE_NET_FAIL": "1"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Could not create internal network", r.stderr)
        self.assertFalse(any(line.startswith("run -d") for line in self.podman_lines()))

    def test_stale_isolation_is_removed_before_it_is_created(self):
        r = self.run_preset("isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = self.podman_lines()
        create = lines.index(f"network create --internal --disable-dns ocy-{self.slug()}")
        self.assertIn(f"rm -f ocy-{self.slug()}-proxy", lines[:create])

    def test_proxy_that_exits_at_start_is_an_error(self):
        r = self.run_preset("isolated", extra_env={"FAKE_PROXY_EXITS": "1"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Could not start proxy", r.stderr)
        self.assertFalse(any(line.startswith("network connect") for line in self.podman_lines()))

    def test_failed_connect_removes_half_started_proxy(self):
        r = self.run_preset("isolated", extra_env={"FAKE_CONNECT_FAIL": "1"})
        self.assertNotEqual(r.returncode, 0)
        lines = self.podman_lines()
        connect = next(i for i, line in enumerate(lines) if line.startswith("network connect"))
        removals = [i for i, line in enumerate(lines) if line == f"rm -f ocy-{self.slug()}-proxy"]
        self.assertTrue(any(i > connect for i in removals), lines)

    def test_isolation_is_torn_down_after_session(self):
        r = self.run_preset("isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(
            self.podman_lines()[-2:],
            [f"rm -f ocy-{self.slug()}-proxy", f"network rm ocy-{self.slug()}"],
        )

    def test_open_preset_starts_no_proxy(self):
        r = self.run_preset("open")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(any(line.startswith("network create") for line in self.podman_lines()))

    def test_open_with_upstream_uses_proxy_and_mounts_config(self):
        self.run_preset("open")
        self.set_policy(
            'network = "open"\n'
            "allowlist = []\n"
            "[upstream]\n"
            'type = "socks5"\n'
            'host = "host.containers.internal"\n'
            "port = 1080\n"
            'no_upstream = ["llm.internal.example"]\n'
        )
        r = self.run_ocy()
        self.assertEqual(r.returncode, 0, r.stderr)
        agent = [line for line in self.podman_lines() if line.startswith("run --rm")][-1]
        self.assertIn(f"--network ocy-{self.slug()}", agent)
        self.assertIn("HTTPS_PROXY=http://10.89.0.5:8888", agent)
        self.assertIn(r"^(.*)(:[0-9]+)?$", (self.folder() / "allowlist").read_text())
        conf = self.folder() / "tinyproxy.conf"
        self.assertIn(f"-v {conf}:/etc/tinyproxy/tinyproxy.conf:ro,z", self.proxy_run())
        self.assertFalse(conf.exists())
        self.assertEqual(
            self.podman_lines()[-2:],
            [f"rm -f ocy-{self.slug()}-proxy", f"network rm ocy-{self.slug()}"],
        )

    def test_upstream_credentials_stay_out_of_the_agent_command(self):
        self.run_preset("open")
        self.set_policy(
            'network = "open"\n'
            "allowlist = []\n"
            "[upstream]\n"
            'type = "http"\n'
            'host = "proxy.example"\n'
            "port = 3128\n"
            'user = "alice"\n'
            'password = "s3cret"\n'
        )
        r = self.run_ocy()
        self.assertEqual(r.returncode, 0, r.stderr)
        agent = [line for line in self.podman_lines() if line.startswith("run --rm")][-1]
        self.assertNotIn("s3cret", agent)
        self.assertNotIn("alice", agent)

    def test_proxy_config_is_not_generated_without_upstream(self):
        r = self.run_preset("isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.folder() / "tinyproxy.conf").exists())

    def test_kill_removes_a_stale_proxy_config(self):
        conf = self.folder() / "tinyproxy.conf"
        conf.parent.mkdir(parents=True, exist_ok=True)
        conf.write_text("stale\n")
        r = self.run_ocy("kill")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(conf.exists())

    def test_open_start_removes_a_stale_proxy_config(self):
        self.run_preset("open")
        conf = self.folder() / "tinyproxy.conf"
        conf.write_text("stale\n")
        r = self.run_ocy()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(conf.exists())

    def test_preset_show(self):
        r = self.run_ocy("preset")
        self.assertIn("No preset set", r.stdout)
        self.run_ocy("preset", "set", "open")
        self.assertEqual(self.run_ocy("preset").stdout.strip(), "open")

    def test_paths_lists_this_folder_and_shared_files(self):
        r = self.run_ocy("paths")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("this folder", r.stdout)
        self.assertIn("shared", r.stdout)
        self.assertIn("~/app", r.stdout)
        self.assertIn("-> /workspace", r.stdout)
        self.assertIn("-> /root", r.stdout)
        self.assertIn("-> /etc/opencode/opencode.json (ro)", r.stdout)
        self.assertIn(f"{self.slug()}/home/.config/opencode/opencode.json", r.stdout)
        self.assertIn("(none set for this folder)", r.stdout)
        self.assertIn("(absent)", r.stdout)
        self.assertNotIn(str(self.home), r.stdout)
        self.assertFalse(self.folder().exists())
        self.assertEqual(self.podman_lines(), [])

    def test_paths_after_a_start_shows_the_chosen_preset(self):
        self.run_preset("open")
        r = self.run_ocy("paths")
        self.assertEqual(r.returncode, 0, r.stderr)
        preset = self.home / ".config/ocy/presets/open"
        self.assertIn(str(preset).replace(str(self.home), "~"), r.stdout)
        self.assertIn("(chosen for this folder)", r.stdout)

    def test_preset_list_shows_templates(self):
        r = self.run_ocy("preset", "list")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split(), ["isolated", "open", "routed"])

    def test_preset_set_rejects_unknown_preset(self):
        r = self.run_ocy("preset", "set", "nope")
        self.assertNotEqual(r.returncode, 0)

    def test_preset_diff_shows_changes_against_template_without_writing(self):
        self.run_ocy("preset", "set", "isolated")
        host = self.home / ".config/ocy/presets/isolated/ocy.toml"
        host.write_text("edited\n")
        r = self.run_ocy("preset", "diff", "isolated")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("-edited", r.stdout)
        self.assertEqual(host.read_text(), "edited\n")

    def test_preset_reset_asks_then_restores_template(self):
        self.run_ocy("preset", "set", "isolated")
        host = self.home / ".config/ocy/presets/isolated/ocy.toml"
        host.write_text("edited\n")
        self.run_ocy("preset", "reset", "isolated", stdin="n\n")
        self.assertEqual(host.read_text(), "edited\n")
        self.run_ocy("preset", "reset", "isolated", stdin="y\n")
        self.assertEqual(host.read_text(), (ocy.TEMPLATES / "isolated" / "ocy.toml").read_text())

    def test_settings_diff_reports_matches_and_changes_without_writing(self):
        self.run_preset("open")
        r = self.run_ocy("settings", "diff")
        self.assertIn("Project settings match the preset.", r.stderr)
        copy = self.folder() / "home/.config/opencode/opencode.json"
        copy.write_text("edited\n")
        r = self.run_ocy("settings", "diff")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("-edited", r.stdout)
        self.assertEqual(copy.read_text(), "edited\n")

    def test_settings_reset_asks_then_applies(self):
        self.run_preset("open")
        copy = self.folder() / "home/.config/opencode/opencode.json"
        copy.write_text("edited\n")
        self.run_ocy("settings", "reset", stdin="n\n")
        self.assertEqual(copy.read_text(), "edited\n")
        self.run_ocy("settings", "reset", stdin="y\n")
        self.assertEqual(copy.read_text(), (self.home / ".config/ocy/presets/open/opencode.jsonc").read_text())

    def test_dry_run_is_rejected_with_a_subcommand(self):
        r = self.run_ocy("--dry-run", "kill")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--dry-run", r.stderr)
        self.assertEqual(self.podman_lines(), [])


@unittest.skipUnless(os.environ.get("OCY_PODMAN_SMOKE"), "set OCY_PODMAN_SMOKE=1 to run against real podman")
class PodmanSmoke(unittest.TestCase):
    def test_proxy_address_is_found_on_real_podman(self):
        slug = f"smoke-{os.getpid()}"
        ocy.settings_dir(slug).mkdir(parents=True, exist_ok=True)
        allowlist = ["^registry\\.npmjs\\.org$"]
        policy = {"network": "isolated", "dns": "", "allowlist": allowlist, "filter": ocy.filter_lines(allowlist)}
        try:
            ip = quiet(ocy.start_isolation, slug, policy)
            self.assertRegex(ip, r"^\d+\.\d+\.\d+\.\d+$")
        finally:
            ocy.remove_isolation(slug)
            shutil.rmtree(ocy.settings_dir(slug), ignore_errors=True)

    def connect(self, slug, ip, target):
        return subprocess.run([
            "podman", "run", "--rm", "--network", ocy.isolation_name(slug),
            "--entrypoint", "sh", ocy.proxy_image(),
            "-c", f"printf 'CONNECT {target} HTTP/1.0\\r\\n\\r\\n' | nc -w 3 {ip} 8888",
        ], capture_output=True, text=True)

    def test_proxy_filters_connect_host_and_port(self):
        slug = f"smoke-filter-{os.getpid()}"
        ocy.settings_dir(slug).mkdir(parents=True, exist_ok=True)
        allowlist = [r"^example\.com:443$"]
        policy = {"network": "isolated", "dns": "", "allowlist": allowlist, "filter": ocy.filter_lines(allowlist)}
        try:
            ip = quiet(ocy.start_isolation, slug, policy)

            allowed = self.connect(slug, ip, "example.com:443")
            self.assertIn("200", allowed.stdout + allowed.stderr)

            wrong_port = self.connect(slug, ip, "example.com:80")
            self.assertIn("403", wrong_port.stdout + wrong_port.stderr)

            blocked = self.connect(slug, ip, "blocked.example.org:443")
            self.assertIn("403", blocked.stdout + blocked.stderr)
        finally:
            ocy.remove_isolation(slug)
            shutil.rmtree(ocy.settings_dir(slug), ignore_errors=True)

    def test_host_without_port_allows_any_connect_port(self):
        slug = f"smoke-any-port-{os.getpid()}"
        ocy.settings_dir(slug).mkdir(parents=True, exist_ok=True)
        allowlist = [r"^example\.com$"]
        policy = {"network": "isolated", "dns": "", "allowlist": allowlist, "filter": ocy.filter_lines(allowlist)}
        try:
            ip = quiet(ocy.start_isolation, slug, policy)
            allowed = self.connect(slug, ip, "example.com:80")
            self.assertIn("200", allowed.stdout + allowed.stderr)
        finally:
            ocy.remove_isolation(slug)
            shutil.rmtree(ocy.settings_dir(slug), ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
