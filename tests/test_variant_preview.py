import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from launchlib import cli, runtime, variant_picker, variants
from launchlib.providers import LaunchError

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "variants"
BLEND = ["--variant", "development", "--layer", "scraping"]


def response(name) -> dict:
    return json.loads((FIXTURES / (name + ".json")).read_text())["response"]


class VariantTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {
            "PATH": str(FIXTURES / "bin") + os.pathsep + os.defpath,
            "HOME": tmp.name, "XDG_CONFIG_HOME": tmp.name,
        }

    def run_cli(self, *args, stdin=""):
        return subprocess.run(
            [sys.executable, ROOT / "agentlaunch", *args],
            text=True, input=stdin, capture_output=True, timeout=10, check=False,
            env=self.env, cwd=self.root,
        )

    def test_cli_and_picker_render_the_same_selection(self):
        result = self.run_cli("preview", "codex", *BLEND)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("browsing (required by scraping)", result.stdout)
        self.assertLess(result.stdout.index("browsing ("), result.stdout.index("scraping ("))
        self.assertEqual(result.stdout.count("software: chromium"), 1)
        self.assertIn("plugins: superpowers@superpowers-dev", result.stdout)
        self.assertIn("skills: scraping", result.stdout)
        picker = self.run_cli("tui", "codex", stdin="2 999\n2\n12\nq\n")
        self.assertIn("enter option numbers", picker.stdout)
        self.assertIn("no recorded preview", picker.stdout)
        self.assertIn(result.stdout, picker.stdout)

    def test_conflict_never_enables_build(self):
        for first, second in (("uk-web", "us-web"), ("us-web", "uk-web")):
            args = ["codex", "--variant", first, "--variant", second]
            cli_result = self.run_cli("preview", *args)
            self.assertEqual(cli_result.returncode, 1)
            self.assertIn('browsing.locale: uk-web="en-GB", us-web="en-US"', cli_result.stderr)
            picker = self.run_cli("tui", *args, stdin="launch\nq\n")
            self.assertIn("setting_conflict", picker.stdout)
            self.assertIn("resolve the draft successfully", picker.stdout)

    def test_missing_executable(self):
        self.env["PATH"] = str(self.root)
        result = self.run_cli("preview", "codex")
        self.assertEqual(result.returncode, 1)
        self.assertIn("tools directory on PATH", result.stderr)

    def test_malformed_resolver_responses(self):
        for output, error in (
            (b"garbage", "invalid agentenv JSON"), (b"null", "schemaVersion"),
            (b'{"schemaVersion":2}', "unsupported"), (b'{"schemaVersion":1}', "different harness"),
        ):
            stub = patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, output))
            binary = patch.object(variants, "_executable")
            failure = self.assertRaisesRegex(LaunchError, error)
            with self.subTest(output=output), binary, stub, failure:
                variants.resolve("codex", "sbx", {"variants": [], "layers": []})

    def test_refresh_preserves_draft_after_catalog_changes(self):
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, self.env))
            stack.enter_context(redirect_stdout(io.StringIO()))
            args = cli.parser().parse_args(["tui", "codex", *BLEND])
            picker = variant_picker.Picker(args, cli.load())
            picker.display()
            changed = dict(variants.catalog(), revision="changed")
            stack.enter_context(patch.object(variants, "catalog", return_value=changed))
            with self.assertRaisesRegex(LaunchError, "catalog changed"):
                picker.prepare()
            picker.edit(["refresh"])
            picker.display()
            self.assertEqual(picker.plan, response("development-scraping"))

    def test_build_rejects_changed_or_unusable_artifacts(self):
        plan = response("development-scraping")
        for change, error in (
            ({"environmentId": "different"}, "changed since preview"),
            ({"artifact": dict(plan["artifact"], buildId="other")}, "changed since preview"),
            ({}, "ready artifact"),
            ({"artifact": dict(plan["artifact"], availability="ready")}, "unusable sbx"),
        ):
            stub = patch.object(variants, "_request", return_value={**plan, **change})
            with stub, self.assertRaisesRegex(LaunchError, error):
                variants.build(plan, {})

    def test_tui_and_cli_launch_prepared_artifact_and_harness_args(self):
        for target in ("sbx", "docker"):
            plan = response("development-scraping")
            plan["target"] = target
            kit = self.root / "kit"
            kit.mkdir(exist_ok=True)
            (kit / "spec.yaml").touch()
            image = "sha256:" + "b" * 64
            built = dict(plan, artifact=dict(plan["artifact"], availability="ready",
                                             reference=str(kit), imageId=image))
            entries = (["launch", "codex", "--" + target], ["tui", "codex", "--runtime", target])
            for entry in entries:
                argv = ["agentlaunch", *entry, *BLEND, "--profile", "native", "--", "--version"]
                with ExitStack() as stack:
                    env = self.env | {"OPENAI_API_KEY": "test"}
                    stack.enter_context(patch.dict(os.environ, env))
                    stack.enter_context(patch.object(sys, "argv", argv))
                    stack.enter_context(patch("builtins.input", return_value="launch"))
                    stack.enter_context(redirect_stdout(io.StringIO()))
                    request = stack.enter_context(
                        patch.object(variants, "_request", side_effect=[plan, built])
                    )
                    stack.enter_context(patch.object(cli, "refresh_catalogs"))
                    launch = stack.enter_context(patch.object(runtime, target, return_value=7))
                    self.assertEqual(cli.main(), 7)
                    option = "workload" if target == "sbx" else "image"
                    expected = str(kit) if target == "sbx" else image
                    self.assertEqual(launch.call_args.kwargs[option], expected)
                    self.assertIn("--version", launch.call_args.args[0])
                    resolve, build = [call.args for call in request.call_args_list]
                    self.assertEqual((resolve[0], build[0]), ("resolve", "build"))
                    self.assertEqual(resolve[1:], build[1:])

    def test_named_vm_rejects_a_different_or_unknown_workload(self):
        state = {"id": "abc", "ready": True}
        record = self.root / "sandboxes/named-test.json"
        record.parent.mkdir()
        vm = {"name": "test", "id": "abc", "workspaces": [str(Path.cwd())]}
        kit = self.root / "kit"
        kit.mkdir()
        with ExitStack() as stack:
            stack.enter_context(patch.object(runtime, "directory", return_value=self.root))
            stack.enter_context(patch.object(runtime, "listing", return_value=vm))
            stack.enter_context(patch.object(runtime, "linked_worktree", return_value=None))
            stack.enter_context(patch.object(runtime, "sbx_path", side_effect=str))
            args = ({"providers": {}}, {"network": "restricted", "allow": []}, (), "test")
            for data in (state, dict(state, kit="old")):
                record.write_text(json.dumps(data))
                with self.assertRaisesRegex(LaunchError, "different or unknown kit"):
                    runtime.sandbox(*args, workload=str(kit))
            record.write_text(json.dumps(dict(state, kit=str(kit))))
            self.assertEqual(runtime.sandbox(*args, workload=str(kit))[0], "test")
