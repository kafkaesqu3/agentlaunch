import hashlib
import io
import json
import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from launchlib import guest, harness, providers, runtime, state

CLI = Path(__file__).resolve().parents[1] / "agentlaunch"


def path_without_host_sbx():
    """Return PATH minus folders holding the host's sbx.

    A host sbx that resolves to sbx.exe (WSL) makes the CLI convert workspace paths to
    Windows form, so tests would depend on what is installed. Tests stub sbx instead.
    """
    folders = os.environ["PATH"].split(os.pathsep)
    return os.pathsep.join(f for f in folders if not (Path(f) / "sbx").exists())


def settings_in(argv):
    """Return the settings Claude was given, inline JSON or a private file."""
    value = argv[argv.index("--settings") + 1]
    return json.loads(value if value.startswith("{") else Path(value).read_text())


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.config = self.root / "agentlaunch" / "config.json"
        self.env = {"PATH": path_without_host_sbx(), "HOME": tmp.name, "XDG_CONFIG_HOME": tmp.name}
        self.run_cli(
            "provider",
            "demo",
            "--url",
            "http://localhost:4000/path/v1/",
            "--key-stdin",
            "--models",
            "one",
            "team/two",
            stdin="test-credential",
        )
        self.run_cli("profile", "work", "--provider", "demo", "--models", "team/two")

    def run_cli(self, *args, stdin="", success=True):
        result = subprocess.run(
            [CLI, *args],
            env=self.env,
            input=stdin,
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result.stdout if success else result.stderr

    def stub(self, name, script):
        binary = self.root / name
        binary.write_text("#!/usr/bin/env python3\n" + script)
        binary.chmod(0o755)
        self.env["PATH"] = str(self.root) + ":" + self.env["PATH"]

    def test_profile_tiers_set_claude_default_models(self):
        self.run_cli("profile", "tiered", "--provider", "demo", "--sonnet", "team/two")
        self.stub(
            "claude",
            """
import os
print(os.environ["ANTHROPIC_DEFAULT_SONNET_MODEL"], os.environ["ANTHROPIC_DEFAULT_HAIKU_MODEL"])
""",
        )
        out = self.run_cli("claude", "--host", "--profile", "tiered", "--model", "one")
        self.assertEqual(out.split(), ["team/two", "one"])

    def test_provider_tiers_apply_unless_the_profile_overrides_them(self):
        config = json.loads(self.config.read_text())
        config["providers"]["demo"]["tiers"] = {"haiku": "team/two", "sonnet": "team/two"}
        self.config.write_text(json.dumps(config))
        self.run_cli("profile", "over", "--provider", "demo", "--sonnet", "one")
        self.stub(
            "claude",
            """
import os
print(os.environ["ANTHROPIC_DEFAULT_HAIKU_MODEL"], os.environ["ANTHROPIC_DEFAULT_SONNET_MODEL"])
""",
        )
        inherited = self.run_cli("claude", "--host", "--profile", "demo").split()
        overridden = self.run_cli("claude", "--host", "--profile", "over").split()
        self.assertEqual(inherited, ["team/two", "team/two"])
        self.assertEqual(overridden, ["team/two", "one"])

    def test_profile_tier_must_exist_in_catalog_and_shortlist(self):
        self.run_cli("profile", "bad", "--provider", "demo", "--opus", "x")
        self.stub("claude", "")
        failure = self.run_cli("claude", "--host", "--profile", "bad", success=False)
        self.assertIn("tier model 'x' is absent", failure)
        short = self.run_cli(
            "profile", "short", "--provider", "demo", "--models", "one", "--haiku", "team/two",
            success=False,
        )
        self.assertIn("tier models must be listed", short)

    def test_profiles_lists_each_profile_with_its_models(self):
        self.run_cli(
            "profile", "tiered", "--provider", "demo", "--model", "one", "--sonnet", "team/two",
            "--classifier", "one",
        )
        self.run_cli("use", "work")
        self.run_cli("set", "codex", "--profile", "tiered")
        self.assertEqual(
            self.run_cli("profiles"),
            "  litellm        provider litellm        no saved catalog\n"
            "  anthropic_url  provider anthropic_url  no saved catalog\n"
            "  demo           provider demo           2 models (catalog)\n"
            "* work           provider demo           1 model (shortlist)\n"
            "  tiered         provider demo           2 models (catalog)  codex default\n"
            "      model       one\n"
            "      sonnet      team/two\n"
            "      classifier  one\n"
            "  native         harness login\n",
        )

    def test_profile_rejects_builtin_profile_names_with_next_steps(self):
        native = self.run_cli("profile", "native", success=False)
        self.assertIn("'native' is the built-in profile for harness login", native)
        self.assertIn("agentlaunch use native", native)
        demo = self.run_cli("profile", "demo", "--provider", "demo", success=False)
        self.assertIn("'demo' is the built-in profile of provider 'demo'", demo)
        self.assertIn("agentlaunch provider demo", demo)

    def test_selected_shortlist_is_used_on_host_launch(self):
        self.run_cli("use", "work")
        self.stub(
            "claude",
            """
import json, os, sys
assert os.environ["ANTHROPIC_AUTH_TOKEN"] == "test-credential"
assert os.environ["ANTHROPIC_BASE_URL"] == "http://localhost:4000/path"
print(json.dumps(sys.argv[1:]))
""",
        )
        args = json.loads(self.run_cli("--host", "--", "-p", "literal $HOME argument"))
        picker = settings_in(args)["modelPicker"]
        self.assertEqual(picker["options"], [{"model": "team/two", "label": "team/two"}])
        self.assertEqual(args[-2:], ["-p", "literal $HOME argument"])
        self.assertEqual(self.run_cli("models", "demo").splitlines(), ["one", "team/two"])
        self.assertEqual(self.run_cli("models", "work").splitlines(), ["team/two"])
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("test-credential", self.run_cli("providers"))

    def test_host_opencode_renders_on_main_screen(self):
        self.stub("opencode", "import os\nprint(os.environ.get('OTUI_USE_ALTERNATE_SCREEN'))\n")
        self.assertEqual(self.run_cli("opencode", "--host").strip(), "false")
        self.env["OTUI_USE_ALTERNATE_SCREEN"] = "true"
        self.assertEqual(self.run_cli("opencode", "--host").strip(), "true")

    def make_kit(self):
        """Create a minimal agentenv kit and stub the node its statusline runs on."""
        kit = self.root / "kit"
        (kit / "claude").mkdir(parents=True)
        (kit / "lib" / "statusline").mkdir(parents=True)
        baseline = {"env": {"BASELINE": "1"}, "enabledPlugins": {"p@m": True}}
        (kit / "claude" / "settings.json").write_text(json.dumps(baseline))
        (kit / "lib" / "statusline" / "claude.mjs").write_text("")
        self.stub("node", "")
        self.env["AGENTLAUNCH_KIT"] = str(kit)
        return kit

    def host_claude_settings(self, *args):
        """Launch the claude stub on the host and return the --settings JSON it received."""
        self.stub("claude", "import json, sys\nprint(json.dumps(sys.argv[1:]))\n")
        return settings_in(json.loads(self.run_cli("claude", "--host", *args)))

    def test_host_claude_launch_applies_agentenv_baseline(self):
        kit = self.make_kit()
        settings = self.host_claude_settings("--profile", "work")
        self.assertEqual(settings["env"]["BASELINE"], "1")
        self.assertNotIn("enabledPlugins", settings)
        self.assertIn("modelPicker", settings)
        self.assertEqual(settings["statusLine"]["type"], "command")
        node, script = shlex.split(settings["statusLine"]["command"])
        self.assertEqual(node, "node")
        self.assertEqual(script, str(kit / "lib" / "statusline" / "claude.mjs"))

    def test_native_host_claude_launch_applies_agentenv_baseline(self):
        self.make_kit()
        settings = self.host_claude_settings()
        self.assertEqual(settings["env"], {"BASELINE": "1"})
        self.assertNotIn("modelPicker", settings)

    def test_guest_claude_launch_keeps_its_own_config(self):
        self.make_kit()
        config = json.loads(self.config.read_text())
        config["guest"] = {"launch": {}}
        self.config.write_text(json.dumps(config))
        settings = self.host_claude_settings("--profile", "work")
        self.assertEqual(sorted(settings), ["env", "modelPicker"])
        self.assertNotIn("BASELINE", settings["env"])

    def test_explicit_profile_without_credential_does_not_launch(self):
        self.run_cli(
            "provider", "nokey", "--url", "http://localhost:4000", "--key-env", "NO_SUCH_KEY_VAR"
        )
        self.stub("claude", "print('launched')")
        failure = self.run_cli("claude", "--host", "--profile", "nokey", success=False)
        self.assertIn("NO_SUCH_KEY_VAR", failure)
        self.assertIn("Not using the harness's own login", failure)

    def test_gateway_launch_pins_routing_over_user_settings(self):
        self.stub("claude", "import json, sys\nprint(json.dumps(sys.argv[1:]))\n")
        argv = json.loads(self.run_cli("claude", "--host", "--profile", "work"))
        env = settings_in(argv)["env"]
        self.assertEqual(env["ANTHROPIC_BASE_URL"], "http://localhost:4000/path")
        self.assertEqual(env["ANTHROPIC_AUTH_TOKEN"], "test-credential")
        self.assertEqual(env["ANTHROPIC_API_KEY"], "")
        self.assertEqual(env["CLAUDE_CODE_USE_BEDROCK"], "")
        path = Path(argv[argv.index("--settings") + 1])
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("test-credential", " ".join(argv))

    def oauth_launch(self, *args, success=True):
        """Launch the claude stub under the anthropic_url OAuth provider and return its argv."""
        self.run_cli("provider", "anthropic_url", "--auth", "oauth")
        self.stub("claude", "import json, sys\nprint(json.dumps(sys.argv[1:]))\n")
        out = self.run_cli("claude", "--host", "--profile", "anthropic_url", *args, success=success)
        return json.loads(out) if success else out

    def test_oauth_provider_launches_claude_pinned_to_anthropic_without_a_key(self):
        # A gateway URL exported in the shell must not redirect the login.
        self.env["ANTHROPIC_BASE_URL"] = "https://gateway.invalid"
        argv = self.oauth_launch()
        env = settings_in(argv)["env"]
        self.assertEqual(env["ANTHROPIC_BASE_URL"], "https://api.anthropic.com")
        for pinned in (
            "ANTHROPIC_AUTH_TOKEN",
            "ANTHROPIC_API_KEY",
            "ANTHROPIC_MODEL",
            "ANTHROPIC_DEFAULT_HAIKU_MODEL",
            "ANTHROPIC_DEFAULT_SONNET_MODEL",
            "ANTHROPIC_DEFAULT_OPUS_MODEL",
            "CLAUDE_CODE_USE_BEDROCK",
        ):
            self.assertEqual(env[pinned], "", pinned)
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", env)
        self.assertNotIn("modelPicker", settings_in(argv))
        self.assertNotIn("--model", argv)
        self.assertTrue(argv[argv.index("--settings") + 1].startswith("{"), "settings stay inline")

    def test_oauth_launch_passes_an_explicit_model(self):
        argv = self.oauth_launch("--model", "claude-opus-5-5")
        self.assertEqual(argv[argv.index("--model") + 1], "claude-opus-5-5")

    def test_oauth_provider_serves_only_claude(self):
        self.run_cli("provider", "demo", "--auth", "oauth")
        failure = self.run_cli("codex", "--host", "--profile", "demo", success=False)
        self.assertIn("Only claude", failure)

    def test_oauth_provider_drops_stored_credentials_and_needs_none(self):
        self.run_cli("provider", "demo", "--auth", "oauth")
        spec = json.loads(self.config.read_text())["providers"]["demo"]
        self.assertEqual(spec["auth"], "oauth")
        self.assertFalse({"api_key", "key_env", "env_file"} & spec.keys())
        self.run_cli("provider", "fresh", "--url", "https://api.anthropic.com", "--auth", "oauth")
        failure = self.run_cli("provider", "demo", "--auth", "bearer", success=False)
        self.assertIn("--auth oauth", failure)

    def test_oauth_provider_rejects_key_options(self):
        failure = self.run_cli(
            "provider", "demo", "--auth", "oauth", "--key-env", "SOME_KEY", success=False
        )
        self.assertIn("takes no key option", failure)

    def test_oauth_provider_has_no_model_catalog_to_sync(self):
        self.run_cli("provider", "fresh", "--url", "https://api.anthropic.com", "--auth", "oauth")
        self.assertIn("OAuth login", self.run_cli("sync", "fresh", success=False))

    def test_stale_private_settings_are_removed_on_launch(self):
        finished = subprocess.Popen(["true"])
        finished.wait()
        stale = self.config.parent / f"claude-{finished.pid}.json"
        stale.write_text("{}")
        self.host_claude_settings("--profile", "work")
        self.assertFalse(stale.exists())

    def test_missing_kit_warns_and_launches_without_baseline(self):
        self.stub("claude", "import json, sys\nprint(json.dumps(sys.argv[1:]))\n")
        self.env["AGENTLAUNCH_KIT"] = str(self.root / "absent")
        result = subprocess.run(
            [CLI, "claude", "--host", "--profile", "work"],
            env=self.env,
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("launching without agentenv's Claude baseline", result.stderr)
        self.assertNotIn("statusLine", settings_in(json.loads(result.stdout)))

    def test_docker_uses_workspace_and_translates_loopback(self):
        self.stub(
            "docker",
            """
import json, sys
from pathlib import Path
cmd = sys.argv[1:]
if cmd[0] == "run":
    assert str(Path.cwd()) + ":/workspace" in cmd
    print("container-id")
elif cmd[0] == "exec" and "python3" in cmd:
    data = json.load(sys.stdin)["config"]
    assert data["providers"]["demo"]["url"] == "http://host.docker.internal:4000/path"
    assert data["providers"]["demo"]["api_key"] == "test-credential"
elif cmd[0] == "exec":
    assert "test-credential" not in str(cmd)
    assert cmd[cmd.index("-w") + 1] == "/workspace"
    entry = cmd.index("/opt/agentenv/docker/entrypoint.sh")
    print(json.dumps(cmd[entry + 1:]))
elif cmd[0] == "rm":
    with Path("cleaned").open("a") as marker:
        print(cmd[-1], file=marker)
""",
        )
        args = json.loads(self.run_cli("opencode", "--docker", "--profile", "work"))
        self.assertEqual(
            args, ["agentlaunch", "launch", "opencode", "--host", "--profile", "work", "--"]
        )
        args = json.loads(self.run_cli("opencode", "--docker", "--profile", "work", "--yolo"))
        self.assertEqual(
            args,
            ["agentlaunch", "launch", "opencode", "--host", "--profile", "work", "--yolo", "--"],
        )
        script = 'printf "%s\\n" "$PWD"'
        args = json.loads(self.run_cli("launch", "shell", "--docker", "--", "-c", script))
        self.assertEqual(args, ["bash", "-c", script])
        self.assertEqual((self.root / "cleaned").read_text().splitlines(), ["container-id"] * 3)

    def test_set_default_is_scoped_and_override_is_transient(self):
        self.run_cli(
            "provider",
            "another",
            "--url",
            "https://second.test",
            "--key-stdin",
            "--models",
            "other",
            stdin="second-key",
        )
        self.run_cli("set", "claude", "--profile", "work")
        self.run_cli("set", "opencode", "--profile", "another")
        self.stub("claude", 'import os; print(os.environ["ANTHROPIC_BASE_URL"])')
        self.stub("opencode", 'import os; print(os.environ["AGENTLAUNCH_API_KEY"])')
        self.assertEqual(
            self.run_cli("claude", "--host", "--profile", "another").strip(), "https://second.test"
        )
        self.assertEqual(self.run_cli("launch", "claude", "--host").strip(), "http://localhost:4000/path")
        self.assertEqual(self.run_cli("opencode", "--host").strip(), "second-key")

    def test_sync_failure_preserves_config(self):
        self.run_cli("provider", "demo", "--url", "http://127.0.0.1:1", "--models", "one")
        before = self.config.read_bytes()
        self.assertIn("GET ", self.run_cli("sync", "work", success=False))
        self.assertEqual(self.config.read_bytes(), before)

    def test_network_mode_is_saved_per_workspace(self):
        self.run_cli("network", "internet")
        other = self.root / "other"
        other.mkdir()
        self.root = other
        self.run_cli("network", "restricted", "--allow", "github.com:443")
        saved = json.loads(self.config.read_text())["workspaces"]
        self.assertEqual(saved[str(other)]["network"], "restricted")
        self.assertEqual(saved[str(other.parent)]["network"], "internet")

    def test_network_update_and_invalid_model(self):
        self.run_cli("network", "restricted", "--allow", "github.com:443")
        saved = json.loads(self.config.read_text())["workspaces"]
        self.assertEqual(saved[str(self.root)]["allow"], ["github.com:443"])
        error = self.run_cli("--host", "--profile", "work", "--model", "missing", success=False)
        self.assertIn("absent", error)

    def test_network_allow_updates_named_sandbox(self):
        before = self.config.read_bytes()
        name = "agentlaunch-jitsi-27dc1d5c8778bdc9"
        self.stub(
            "sbx",
            """
import json, sys
print(json.dumps(sys.argv[1:]))
""",
        )
        result = self.run_cli(
            "network", "allow", "--sandbox", name,
            "--allow", "32.191.81.64", "--allow", "github.com:443",
        )
        self.assertEqual(
            [json.loads(line) for line in result.splitlines()],
            [
                ["policy", "allow", "network", "--sandbox", name, "32.191.81.64"],
                ["policy", "allow", "network", "--sandbox", name, "github.com:443"],
            ],
        )
        self.assertIn("--allow", self.run_cli("network", "allow", "--sandbox", name, success=False))
        self.assertEqual(self.config.read_bytes(), before)

    def test_network_allow_infers_only_running_workspace_sandbox(self):
        self.stub(
            "sbx",
            """
import json, sys
from pathlib import Path
args = sys.argv[1:]
if args == ["ls", "--json"]:
    print(Path("inventory").read_text())
else:
    print(json.dumps(args))
""",
        )
        inventory = self.root / "inventory"
        workspace = str(self.root)
        items = [
            {"name": "other", "status": "running", "workspaces": ["/other"]},
            {"name": "old", "status": "stopped", "workspaces": [workspace]},
        ]
        args = ("network", "allow", "--allow", "32.191.81.64")
        inventory.write_text(json.dumps(items))
        self.assertIn("no running sandbox", self.run_cli(*args, success=False))
        items.append({"name": "jitsi", "status": "Running", "workspaces": [workspace]})
        inventory.write_text(json.dumps(items))
        self.assertEqual(
            json.loads(self.run_cli(*args)),
            ["policy", "allow", "network", "--sandbox", "jitsi", "32.191.81.64"],
        )
        items.append({"name": "jitsi-2", "status": "running", "workspaces": [workspace]})
        inventory.write_text(json.dumps(items))
        self.assertIn("jitsi, jitsi-2", self.run_cli(*args, success=False))

    def test_legacy_harness_profiles_keep_their_models_and_keys(self):
        config = json.loads(self.config.read_text())
        config.pop("version")
        config.update(
            default_profile="codex-demo",
            profiles={
                "codex-demo": {
                    "agent": "codex",
                    "runtime": "sbx",
                    "provider": "demo",
                    "model": "one",
                },
                "short": {
                    "agent": "claude",
                    "runtime": "docker",
                    "provider": "demo",
                    "models": ["team/two"],
                },
            },
        )
        self.config.write_text(json.dumps(config))
        self.run_cli("set", "opencode", "--profile", "short")
        migrated = json.loads(self.config.read_text())
        self.assertEqual(migrated["default_agent"], "codex")
        self.assertEqual(migrated["default_profile"], "demo")
        self.assertEqual(migrated["model_preferences"]["codex"]["demo"], "one")
        self.assertEqual(
            migrated["profiles"]["short"], {"provider": "demo", "models": ["team/two"]}
        )
        self.assertEqual(migrated["providers"]["demo"]["api_key"], "test-credential")

    def test_guest_sync_and_defaults_survive_reentry_and_key_rotation(self):
        source = json.loads(self.config.read_text())
        guest_root = self.root / "guest"
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(guest_root)}, clear=True):
            incoming = guest.snapshot(source)
            guest.import_config(incoming)
            local = state.load()
            local["defaults"]["codex"] = "work"
            local["providers"]["demo"]["models"] = ["new-remote-model"]
            path = state.directory() / "config.json"
            state.save(path, local)
            guest.import_config(incoming)
            self.assertEqual(state.load()["providers"]["demo"]["models"], ["new-remote-model"])
            source["providers"]["demo"]["api_key"] = "rotated"
            guest.import_config(guest.snapshot(source))
            self.assertEqual(state.load()["providers"]["demo"]["api_key"], "rotated")
            self.assertEqual(state.load()["defaults"]["codex"], "work")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(self.config.read_text())["defaults"], {})

    def test_guest_opencode_lists_every_provider_with_a_catalog(self):
        source = json.loads(self.config.read_text())
        source["providers"]["bare"] = {"url": "http://bare.test", "api_key": "k"}  # no catalog
        oc = self.root / "guest" / "opencode"
        oc.mkdir(parents=True)
        (oc / "opencode.json").write_text(json.dumps({"share": "disabled"}))
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root / "guest")}, clear=True):
            guest.import_config(guest.snapshot(source))
        written = json.loads((oc / "opencode.json").read_text())
        self.assertEqual(written["share"], "disabled")
        self.assertEqual(set(written["provider"]), {"demo"})
        demo = written["provider"]["demo"]
        self.assertEqual(demo["options"]["apiKey"], "test-credential")
        self.assertEqual(set(demo["models"]), {"one", "team/two"})
        self.assertEqual((oc / "opencode.json").stat().st_mode & 0o777, 0o600)

    def test_guest_without_opencode_config_is_left_alone(self):
        source = json.loads(self.config.read_text())
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root / "guest")}, clear=True):
            guest.import_config(guest.snapshot(source))
        self.assertFalse((self.root / "guest" / "opencode").exists())

    def enter_guest(self, launch=None):
        """Import this host's snapshot into a guest config dir and point the CLI at it."""
        source = json.loads(self.config.read_text())
        guest_root = self.root / "guest"
        incoming = guest.snapshot(source)
        if launch:
            incoming["guest_launch"] = launch
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(guest_root)}, clear=True):
            guest.import_config(incoming)
        self.env["XDG_CONFIG_HOME"] = str(guest_root)

    def test_bare_launch_in_guest_reuses_saved_launch(self):
        self.enter_guest(
            {"agent": "claude", "profile": "work", "model": "team/two", "skip_permissions": True}
        )
        self.stub(
            "claude",
            "import os, sys\nprint(os.environ['ANTHROPIC_MODEL'], *sys.argv[1:])\n",
        )
        out = self.run_cli("launch", "claude")
        self.assertTrue(out.startswith("team/two "), out)
        self.assertIn("--dangerously-skip-permissions", out)
        saved = json.loads((self.root / "guest" / "agentlaunch" / "config.json").read_text())
        self.assertEqual(saved["guest"]["launch"]["claude"]["profile"], "work")
        self.assertNotIn("guest_launch", saved)
        self.assertNotIn("guest", json.loads(self.config.read_text()))

    def test_guest_rejects_nested_sandbox(self):
        self.enter_guest()
        self.assertIn("nested sandboxes", self.run_cli("launch", "claude", "--sbx", success=False))

    def test_missing_sbx_warns(self):
        self.assertIn(
            "sbx is not installed", self.run_cli("launch", "shell", "--sbx", success=False)
        )

    def test_private_config_and_profile_errors(self):
        self.assertIn("unknown profile", self.run_cli("--profile", "bad", success=False))
        self.config.chmod(0o644)
        self.assertIn("chmod 600", self.run_cli("providers", success=False))

    def test_shell_rejects_host_runtime_and_harness_options(self):
        self.assertIn(
            "requires sbx or Docker",
            self.run_cli("launch", "shell", "--host", success=False),
        )
        self.assertIn(
            "accepts runtime options",
            self.run_cli("launch", "shell", "--profile", "work", success=False),
        )

    def test_new_sandbox_warns_about_older_ones_with_saved_conversations(self):
        self.env["AGENTLAUNCH_KIT"] = "test/kit"
        self.stub(
            "sbx",
            """
import json, sys
from pathlib import Path
cmd = sys.argv[1:]
db = Path("inventory")
items = json.loads(db.read_text())
if cmd[0] == "ls":
    print(json.dumps(items))
elif cmd[0] == "create":
    items.append({"name": cmd[2], "id": "id" + cmd[2], "workspaces": [str(Path.cwd())]})
    db.write_text(json.dumps(items))
elif cmd[0] == "stop":
    Path("stopped").write_text(cmd[1])
elif cmd[0] == "exec" and "sqlite3" in cmd[-1]:
    print(Path("scan").read_text())
""",
        )
        old = {"name": "sbx-old", "id": "old", "status": "stopped", "workspaces": [str(self.root)]}
        (self.root / "inventory").write_text(json.dumps([old]))
        (self.root / "scan").write_text("{}")
        launch = ["launch", "shell", "--sbx"]
        quiet = subprocess.run([CLI, *launch], env=self.env, cwd=self.root,
                               capture_output=True, text=True, check=False)
        self.assertNotIn("conversation", quiet.stderr)
        (self.root / "inventory").write_text(json.dumps([old]))
        (self.root / "scan").write_text(json.dumps({"claude": [3, 1_700_000_000]}))
        loud = subprocess.run([CLI, *launch], env=self.env, cwd=self.root,
                              capture_output=True, text=True, check=False)
        self.assertIn("sbx-old (stopped)", loud.stderr)
        self.assertIn("claude: 3 conversation(s)", loud.stderr)
        self.assertEqual((self.root / "stopped").read_text(), "sbx-old")

    def test_sandbox_identity_reuse_and_network_change(self):
        self.env["AGENTLAUNCH_KIT"] = "test/kit"
        self.root = self.root / ("My__Project 📦 " + "x" * 60)
        self.root.mkdir()
        self.run_cli("provider", "demo", "--sbx-placeholder", "sbx-cs-test-placeholder")
        self.env["LITELLM_MASTER_KEY"] = "unrelated-host-key"
        self.stub(
            "claude",
            'import os; assert os.environ["ANTHROPIC_AUTH_TOKEN"] == "test-credential"',
        )
        self.run_cli("claude", "--host", "--profile", "work")
        self.stub(
            "sbx",
            """
import json, sys
from pathlib import Path
cmd = sys.argv[1:]
db = Path("inventory")
items = json.loads(db.read_text()) if db.exists() else []
if cmd[0] == "ls":
    print(json.dumps(items))
elif cmd[0] == "create":
    items.append({"name":cmd[2], "id":"id" + cmd[2], "workspaces":[str(Path.cwd())]})
    db.write_text(json.dumps(items))
elif cmd[0] == "policy":
    print("Network policy updated")
    with Path("rules").open("a") as f:
        print(json.dumps(cmd), file=f)
elif cmd[0] == "exec":
    if "python3" in cmd:
        data = json.load(sys.stdin)["config"]
        assert data["providers"]["demo"]["api_key"] == "sbx-cs-test-placeholder"
        assert "test-credential" not in json.dumps(data)
        assert "workspaces" not in data
        assert "unrelated-host-key" not in json.dumps(data)
        assert "key_env" not in data["providers"]["litellm"]
    else:
        entry = cmd.index("/opt/agentenv/docker/entrypoint.sh")
        assert cmd[cmd.index("-w") + 1] == str(Path.cwd())
        if cmd[entry + 1] == "bash":
            print(json.dumps(cmd[entry + 1:]))
        else:
            print(json.dumps(cmd[cmd.index("agentlaunch") + 1:]))
""",
        )
        self.run_cli("use", "work")
        args = ("--profile", "work")
        expected = ["launch", "claude", "--host", "--profile", "work", "--yolo", "--"]
        for options in ((), args, (*args, "--sbx"), (*args, "--runtime", "sbx")):
            with self.subTest(options=options):
                self.assertEqual(json.loads(self.run_cli(*options)), expected)
        self.run_cli("codex", "--sbx", "--profile", "demo")
        self.assertEqual(json.loads(self.run_cli("shell")), ["bash"])
        script = 'printf "%s\\n" "$PWD"'
        self.assertEqual(
            json.loads(self.run_cli("launch", "shell", "--", "-c", script)),
            ["bash", "-c", script],
        )
        inventory = self.root / "inventory"
        items = json.loads(inventory.read_text())
        self.assertEqual(len(items), 1)
        self.assertRegex(items[0]["name"], r"^sbx-my-project-x+-[0-9a-f]{6}$")
        self.assertLessEqual(len(items[0]["name"]), 63)
        self.assertEqual(
            json.loads(self.run_cli(*args, "--check-permissions")),
            ["launch", "claude", "--host", "--profile", "work", "--"],
        )
        self.run_cli("network", "internet")
        self.run_cli(*args)
        rules = [json.loads(line) for line in (self.root / "rules").read_text().splitlines()]
        self.assertTrue({
            "100.111.157.51",
            "100.85.107.118",
            "100.85.107.118:8080",
            "host.docker.internal:4000",
            "mcp.exa.ai:443",
            "models.opencode.ai:443",
            "mother.taild22c7.ts.net:4000",
            "opencode.ai:443",
            "releases.astral.sh:443",
        }.issubset(r[-1] for r in rules[:-1]))
        self.assertEqual(rules[-1][-1], "**")
        self.assertEqual(len({r[-2] for r in rules[:-1]}), 1)
        self.assertNotEqual(rules[0][-2], rules[-1][-2])
        items = json.loads(inventory.read_text())
        items[-1]["id"] = "different-id"
        inventory.write_text(json.dumps(items))
        self.assertIn("identity mismatch", self.run_cli(*args, success=False))
        self.assertEqual(json.loads(self.run_cli("--sbx", "scratch", *args))[1], "claude")
        self.assertEqual(json.loads(self.run_cli("--sbx", "scratch"))[0], "launch")
        self.assertEqual(
            [i["name"] for i in json.loads(inventory.read_text())].count("scratch"), 1
        )
        self.assertIn("invalid sandbox name", self.run_cli("--sbx", "Bad Name", success=False))

    def test_internet_flag_applies_to_one_launch(self):
        self.assertIn("only to sbx", self.run_cli("--host", "--internet", success=False))
        self.env["AGENTLAUNCH_KIT"] = "test/kit"
        self.stub(
            "sbx",
            """
import json, sys
from pathlib import Path
cmd = sys.argv[1:]
db = Path("inventory")
items = json.loads(db.read_text()) if db.exists() else []
if cmd[0] == "ls":
    print(json.dumps(items))
elif cmd[0] == "create":
    items.append({"name": cmd[2], "id": "id" + cmd[2], "workspaces": [str(Path.cwd())]})
    db.write_text(json.dumps(items))
elif cmd[0] == "policy":
    with Path("rules").open("a") as f:
        print(json.dumps(cmd), file=f)
""",
        )
        self.run_cli("shell", "--internet")
        rules = [json.loads(line) for line in (self.root / "rules").read_text().splitlines()]
        self.assertEqual(rules[-1][-1], "**")
        self.assertEqual(json.loads(self.config.read_text())["workspaces"], {})

    def test_mount_flag_passes_extra_workspaces_to_create(self):
        self.assertIn("only to sbx", self.run_cli("--host", "--mount", "x", success=False))
        self.env["AGENTLAUNCH_KIT"] = "test/kit"
        extra = self.root / "extra"
        extra.mkdir()
        self.stub(
            "sbx",
            """
import json, sys
from pathlib import Path
cmd = sys.argv[1:]
db = Path("inventory")
items = json.loads(db.read_text()) if db.exists() else []
if cmd[0] == "ls":
    print(json.dumps(items))
elif cmd[0] == "create":
    with Path("creates").open("a") as f:
        print(json.dumps(cmd), file=f)
    items.append({"name": cmd[2], "id": "id" + cmd[2], "workspaces": [str(Path.cwd())]})
    db.write_text(json.dumps(items))
""",
        )
        self.run_cli("shell", "--mount", f"{extra}:/data:ro")
        self.run_cli("shell", "--mount", f"{extra}:/data:ro")
        self.run_cli("shell")
        creates = [json.loads(x) for x in (self.root / "creates").read_text().splitlines()]
        self.assertEqual(len(creates), 2)
        self.assertEqual(creates[0][-2:], [str(self.root), f"{extra.resolve()}:/data:ro"])
        self.assertEqual(creates[1][-1], str(self.root))
        self.assertNotEqual(creates[0][2], creates[1][2])
        self.assertIn("not found", self.run_cli("shell", "--mount", "/nope", success=False))

    def test_sandbox_reopens_existing_hash_only_name(self):
        self.env["AGENTLAUNCH_KIT"] = "test/kit"
        self.run_cli("network", "internet")
        identity = json.dumps([str(self.root), "test/kit", "internet", ["**"]])
        name = "agentlaunch-" + hashlib.sha256(identity.encode()).hexdigest()[:16]
        record = self.config.parent / "sandboxes" / (name + ".json")
        record.parent.mkdir()
        record.write_text(json.dumps({"id": "existing-id", "ready": True}))
        inventory = [{"name": name, "id": "existing-id", "workspaces": [str(self.root)]}]
        (self.root / "inventory").write_text(json.dumps(inventory))
        self.stub(
            "sbx",
            """
import sys
from pathlib import Path
cmd = sys.argv[1:]
if cmd[0] == "ls":
    print(Path("inventory").read_text())
elif cmd[0] == "exec":
    print(cmd[cmd.index("-w") + 2] if "-w" in cmd else "", end="")
else:
    sys.exit(f"unexpected sbx command: {cmd[0]}")
""",
        )
        self.assertEqual(self.run_cli("shell"), name)

    def test_linked_worktree_runs_on_clone_and_syncs_commits_back(self):
        self.env["AGENTLAUNCH_KIT"] = "test/kit"
        self.stub(
            "sbx",
            """
import json, os, subprocess, sys
from pathlib import Path
cmd = sys.argv[1:]
state = Path(__file__).parent
db, clone = state / "inventory", state / "clone"
mount = state / "source"
items = json.loads(db.read_text()) if db.exists() else []
if cmd[0] == "ls":
    print(json.dumps(items))
elif cmd[0] == "create":
    assert cmd[3] == "--clone", cmd
    source = cmd[-1]
    subprocess.run(["git", "clone", "-q", source, str(clone)], check=True)
    # Like sbx, point the clone's origin at the host's upstream, which is unreachable here.
    bogus = "https://invalid.example/repo.git"
    subprocess.run(["git", "-C", clone, "remote", "set-url", "origin", bogus], check=True)
    subprocess.run(["git", "-C", source, "remote", "add", "sandbox-" + cmd[2], clone], check=True)
    mount.symlink_to(source, target_is_directory=True)
    mounts = [f"{source}:{mount}:ro"]
    items.append({"name": cmd[2], "id": "id", "workspaces": [source], "mounts": mounts})
    db.write_text(json.dumps(items))
elif cmd[0] == "exec" and "python3" in cmd:
    sys.stdin.read()
elif cmd[0] == "exec":
    if "-w" in cmd:
        cwd = Path(cmd[cmd.index("-w") + 1])
        if not cwd.is_relative_to(clone):
            sys.exit(f"chdir to {cwd}: No such file or directory")
        run = cmd[cmd.index("-w") + 3:]
    else:
        cwd, run = clone, cmd[2:]
        if os.environ.get("STUB_NO_CLONE"):
            cwd = state
    if "/opt/agentenv/docker/entrypoint.sh" not in run:
        sys.exit(subprocess.run(run, cwd=cwd).returncode)
    n = len(list(cwd.glob("agent*")))
    (cwd / f"agent{n}.txt").write_text("agent")
    subprocess.run(["git", "add", "."], cwd=cwd, check=True)
    subprocess.run(["git", "commit", "-qm", f"agent {n}"], cwd=cwd, check=True)
    if os.environ.get("STUB_HOST_COMMIT"):
        Path("host.txt").write_text("host")
        subprocess.run(["git", "add", "host.txt"], check=True)
        subprocess.run(["git", "commit", "-qm", "host"], check=True)
    print(json.dumps([str(cwd.relative_to(clone))] + run[1:]))
""",
        )
        main, wt = self.root / "main", self.root / "wt"

        def git(*args, cwd=main):
            return subprocess.run(
                ["git", *args], cwd=cwd, env=self.env, check=True, capture_output=True, text=True
            ).stdout.strip()

        main.mkdir()
        git("init", "-q", "-b", "main")
        git("config", "user.name", "Host Person")
        git("config", "user.email", "host@example.com")
        (main / "sub").mkdir()
        (main / "sub" / "keep").write_text("")
        git("add", ".")
        git("commit", "-qm", "init")
        git("worktree", "add", "-q", "-b", "feature", str(wt))
        self.root = wt / "sub"

        self.assertEqual(json.loads(self.run_cli("shell")), ["sub", "bash"])
        clone = self.root.parents[1] / "clone"
        self.assertEqual(git("remote", "get-url", "origin", cwd=clone), "https://invalid.example/repo.git")
        self.assertEqual(git("remote", "get-url", "host", cwd=clone), str(clone.with_name("source")))
        self.assertEqual(git("log", "-1", "--format=%s", cwd=wt), "agent 0")
        self.assertEqual(
            git("log", "-1", "--format=%an <%ae> %cn <%ce>", cwd=wt),
            "Host Person <host@example.com> Host Person <host@example.com>",
        )
        self.assertTrue((wt / "sub" / "agent0.txt").is_file())

        self.env["STUB_HOST_COMMIT"] = "1"
        self.run_cli("shell")
        self.assertEqual(git("log", "-1", "--format=%s", cwd=wt), "host")
        name = json.loads((self.root.parents[1] / "inventory").read_text())[0]["name"]
        self.assertEqual(git("log", "-1", "--format=%s", f"sandbox-{name}/feature"), "agent 1")

        self.env["STUB_NO_CLONE"] = "1"
        error = self.run_cli("shell", success=False)
        self.assertIn("cannot locate the writable clone", error)
        self.assertIn(f"sbx exec -it {name} bash", error)
        del self.env["STUB_NO_CLONE"]

        git("config", "--unset", "user.email")
        self.assertIn("user.email", self.run_cli("shell", success=False))
        git("config", "user.email", "host@example.com")

        git("switch", "-q", "--detach", cwd=wt)
        self.assertIn("detached HEAD", self.run_cli("shell", success=False))

    def test_sandbox_guest_applies_harness_permissions(self):
        cases = (
            ("claude", "--dangerously-skip-permissions", ("-p", "hello")),
            ("codex", "--dangerously-bypass-approvals-and-sandbox", ("exec", "hello")),
            ("opencode", "--auto", ()),
            ("opencode", "--auto", ("run", "hello")),
        )
        for agent, flag, extra in cases:
            with self.subTest(agent=agent, extra=extra):
                self.stub(agent, "import json, sys\nprint(json.dumps(sys.argv[1:]))")
                guest = self.run_cli(
                    agent, "--host", "--profile", "work", "--skip-permissions", "--", *extra
                )
                host = self.run_cli(agent, "--host", "--profile", "work", "--", *extra)
                self.assertIn(flag, json.loads(guest))
                self.assertNotIn(flag, json.loads(host))


    def test_classifier_selects_auto_mode_for_claude_only(self):
        self.run_cli("provider", "demo", "--classifier", "claude-sonnet-4-6")
        self.stub(
            "claude",
            "import json, os, sys\n"
            'print(json.dumps([os.environ.get("CLAUDE_CODE_AUTO_MODE_MODEL"),'
            ' os.environ.get("CLAUDE_CODE_AUTO_MODE_SERVER"), sys.argv[1:]]))',
        )
        model, server, argv = json.loads(
            self.run_cli("claude", "--host", "--profile", "work", "--skip-permissions", "--")
        )
        self.assertEqual((model, server), ("claude-sonnet-4-6", "0"))
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "auto")
        self.assertNotIn("--dangerously-skip-permissions", argv)
        model, _, argv = json.loads(self.run_cli("claude", "--host", "--profile", "work", "--"))
        self.assertEqual(model, "claude-sonnet-4-6")
        self.assertNotIn("--permission-mode", argv)
        self.run_cli("profile", "work", "--classifier", "claude-haiku-5-5")
        model, _, _ = json.loads(self.run_cli("claude", "--host", "--profile", "work", "--"))
        self.assertEqual(model, "claude-haiku-5-5")
        self.run_cli("profile", "work", "--classifier", "")
        self.run_cli("provider", "demo", "--classifier", "")
        model, server, argv = json.loads(
            self.run_cli("claude", "--host", "--profile", "work", "--skip-permissions", "--")
        )
        self.assertEqual((model, server), (None, None))
        self.assertIn("--dangerously-skip-permissions", argv)


class ProviderTests(unittest.TestCase):
    def test_paginated_anthropic_catalog(self):
        gateway = providers.Gateway("example", "https://example.test/path", "anthropic", "k", True)
        pages = [
            {"data": [{"id": "a"}], "has_more": True, "last_id": "a"},
            {"data": [{"id": "a"}, {"id": "b"}]},
        ]
        with patch.object(providers, "build_opener") as build:
            open_page = build.return_value.open
            open_page.side_effect = [io.BytesIO(json.dumps(page).encode()) for page in pages]
            self.assertEqual(providers.discover(gateway), ["a", "b"])
            request = open_page.call_args.args[0]
            self.assertEqual(request.full_url, "https://example.test/path/v1/models?after_id=a")
            self.assertEqual(request.get_header("X-api-key"), "k")

    def test_invalid_endpoint(self):
        for url in ["https://user:secret@x", "file:///tmp/test", "https://x/#token"]:
            with self.subTest(url=url), self.assertRaises(providers.LaunchError):
                providers.base(url)

    def test_codex_anthropic_protocol_error(self):
        gateway = providers.Gateway("example", "https://example.test", "anthropic", "k")
        with self.assertRaisesRegex(providers.LaunchError, "Responses API"):
            harness.codex(gateway, ["a"], "a")

    def test_sandbox_list_error_does_not_create(self):
        failing = patch.object(runtime.subprocess, "check_output", side_effect=OSError("no daemon"))
        with failing, self.assertRaisesRegex(OSError, "no daemon"):
            runtime.listing("example")

    def test_project_slug_uses_last_folder_of_windows_or_posix_path(self):
        self.assertEqual(runtime.project_slug("C:\\Users\\d\\Projects\\My App\\"), "my-app")
        self.assertEqual(runtime.project_slug("/home/d/my_proj"), "my-proj")

    def test_sbx_path_converts_only_for_windows_exe(self):
        with patch.object(runtime.shutil, "which", return_value="/x/sbx.exe"), patch.object(
            runtime.os.path, "realpath", return_value="/x/sbx.exe"
        ), patch.object(runtime.subprocess, "check_output", return_value="C:\\w\n") as call:
            self.assertEqual(runtime.sbx_path("/mnt/c/w"), "C:\\w")
            call.assert_called_once_with(["wslpath", "-w", "/mnt/c/w"], text=True)
        with patch.object(runtime.shutil, "which", return_value="/x/sbx"), patch.object(
            runtime.os.path, "realpath", return_value="/x/sbx"
        ):
            self.assertEqual(runtime.sbx_path("/mnt/c/w"), "/mnt/c/w")

    def test_sbx_profile_falls_back_to_native_or_explains(self):
        from argparse import Namespace

        from launchlib import cli

        config = {"providers": {"litellm": {"key_env": "K"}}, "defaults": {}}
        args = Namespace(profile=None)
        self.assertEqual(
            cli.sbx_profile(args, config, "codex", "litellm", "litellm"), ("native", "native")
        )
        with self.assertRaisesRegex(providers.LaunchError, "sbx-placeholder"):
            cli.sbx_profile(Namespace(profile="litellm"), config, "codex", "litellm", "litellm")
        config["providers"]["litellm"]["sbx_placeholder"] = "sbx-cs-x"
        self.assertEqual(
            cli.sbx_profile(args, config, "codex", "litellm", "litellm"), ("litellm", "litellm")
        )

    def test_oauth_provider_needs_no_sbx_credential_and_survives_the_snapshot(self):
        from argparse import Namespace

        from launchlib import cli

        spec = {"url": "https://api.anthropic.com", "auth": "oauth"}
        config = {"providers": {"oauth": spec}, "defaults": {}, "workspaces": {}}
        self.assertEqual(
            cli.sbx_profile(Namespace(profile="oauth"), config, "claude", "oauth", "oauth"),
            ("oauth", "oauth"),
        )
        for sbx in (True, False):
            self.assertEqual(guest.snapshot(config, sbx=sbx)["providers"]["oauth"], spec)

    def test_openrouter_models_filtered_from_rdsec(self):
        models = [
            "claude-sonnet-5",
            "deepseek-v4.1-flash-openrouter",
            "minimax-m3",
            "gpt-5.4-mini",
            "step-5-preview",
            "mistral-large-4",
            "glm-5.2-openrouter",
            "gemini-3.5-flash",
        ]
        filtered_rdsec = providers.filter_openrouter_models(models, "rdsec")
        self.assertEqual(filtered_rdsec, ["claude-sonnet-5", "gpt-5.4-mini", "gemini-3.5-flash"])
        filtered_ccug = providers.filter_openrouter_models(models, "rdsec-ccug")
        self.assertEqual(filtered_ccug, ["claude-sonnet-5", "gpt-5.4-mini", "gemini-3.5-flash"])
        filtered_other = providers.filter_openrouter_models(models, "litellm")
        self.assertEqual(filtered_other, models)

class MissingCredentialTests(unittest.TestCase):
    def test_missing_key_falls_back_to_harness_login(self):
        from launchlib import cli

        config = {
            "default_profile": "litellm",
            "defaults": {},
            "model_preferences": {},
            "providers": {"litellm": dict(providers.PRESETS["litellm"])},
            "profiles": {},
        }
        with patch.dict(os.environ, {}, clear=False) as env:
            env.pop("LITELLM_MASTER_KEY", None)
            with patch("sys.stderr", io.StringIO()):
                cmd, _ = cli.local_command(config, config["default_profile"], "opencode", None)
        self.assertEqual(cmd[0], "opencode")

    def test_explicit_profile_without_key_fails_instead_of_falling_back(self):
        from launchlib import cli

        config = {
            "default_profile": "litellm",
            "defaults": {},
            "model_preferences": {},
            "providers": {"litellm": dict(providers.PRESETS["litellm"])},
            "profiles": {},
        }
        with patch.dict(os.environ, {}, clear=False) as env:
            env.pop("LITELLM_MASTER_KEY", None)
            with self.assertRaisesRegex(providers.LaunchError, "Not using the harness's own login"):
                cli.local_command(config, "litellm", "claude", None, explicit=True)


class KeepShellTests(unittest.TestCase):
    def run_wrapper(self, harness_body, sigint=False):
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp) / "entry.sh"
            entry.write_text('#!/bin/bash\n[ "$1" = bash ] && { echo SHELL; exit 0; }\n'
                             + harness_body + "\n")
            entry.chmod(0o755)
            cmd = runtime.entry(["agent"], True)
            cmd[3] = str(entry)
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, text=True, start_new_session=True
            )
            if sigint:
                import signal
                import time
                time.sleep(0.5)
                os.killpg(proc.pid, signal.SIGINT)
            return proc.communicate(timeout=10)[0]

    def test_without_keep_shell_runs_entrypoint_directly(self):
        self.assertEqual(runtime.entry(["a", "b"], False), [runtime.ENTRY, "a", "b"])

    def test_shell_follows_harness_exit(self):
        self.assertEqual(self.run_wrapper("echo AGENT; exit 3"), "AGENT\nSHELL\n")

    def test_shell_follows_harness_killed_by_interrupt(self):
        out = self.run_wrapper("echo AGENT; sleep 5", sigint=True)
        self.assertEqual(out, "AGENT\nSHELL\n")
