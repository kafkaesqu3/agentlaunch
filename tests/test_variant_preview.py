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

from launchlib import variant_picker, variants
from launchlib.providers import LaunchError

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "variants"


def response(name):
    return json.loads((FIXTURES / (name + ".json")).read_text())["response"]


class PreviewTests(unittest.TestCase):
    def run_cli(self, *args, stdin="", fixture=True):
        with tempfile.TemporaryDirectory() as home:
            path = str(FIXTURES / "bin") + os.pathsep + os.defpath if fixture else home
            return subprocess.run(
                [sys.executable, ROOT / "agentlaunch", *args],
                text=True, input=stdin, capture_output=True, timeout=10, check=False,
                env={"PATH": path, "HOME": home, "XDG_CONFIG_HOME": home}, cwd=home,
            )

    def test_preview_resolves_selection_through_agentenv(self):
        result = self.run_cli(
            "preview", "codex", "--variant", "development", "--layer", "scraping"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for origin in ("developer (from development)", "code-review (from development)",
                       "browsing (required by scraping)", "scraping (selected)"):
            self.assertIn(origin, result.stdout)
        self.assertLess(result.stdout.index("browsing ("), result.stdout.index("scraping ("))
        self.assertEqual(result.stdout.count("software: Chromium"), 1)
        self.assertIn("pilot-sbx-codex-01", result.stdout)
        self.assertIn("Artifact state: ready", result.stdout)

    def test_reverse_conflicting_recipes(self):
        for first, second in (("chromium-dev", "firefox-dev"), ("firefox-dev", "chromium-dev")):
            result = self.run_cli("preview", "codex", "--variant", first, "--variant", second)
            self.assertEqual(result.returncode, 1)
            self.assertIn('browsing.browser: chromium-dev = "chromium", firefox-dev = "firefox"',
                          result.stdout)
            self.assertNotIn("Environment ", result.stdout)

    def test_picker_toggles_and_recovers_from_unrecorded_selection(self):
        result = self.run_cli("tui", "codex", stdin="1 999\n1\n8\n1 8 3 4\nquit\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        for phrase in ("pilot-sbx-codex-base", "Enter option numbers", "no recorded preview",
                       "[x] development", "[x] scraping", "pilot-sbx-codex-01", "browsing.browser"):
            self.assertIn(phrase, result.stdout)

    def test_missing_executable(self):
        result = self.run_cli("preview", "codex", fixture=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("variant-capable agentenv on PATH", result.stderr)

    def test_protocol_errors_are_actionable(self):
        for output, error in (
            ("garbage", "invalid JSON"), ("null", "version 1 object"),
            ('{"version": 8}', "version 1 object"),
            ('{"version": 1, "catalog_revision": "changed"}', "different catalog revision"),
            (json.dumps(dict(response("browser-conflict"), environment={})), "invalid agentenv"),
        ):
            result = subprocess.CompletedProcess([], 0, stdout=output, stderr="")
            stub = patch("subprocess.run", return_value=result)
            with self.subTest(output=output), stub, self.assertRaisesRegex(LaunchError, error):
                variants.preview("codex", "sbx", "pilot-1", variants=[], layers=[])

    def test_editing_pins_revision_and_refresh_preserves_draft(self):
        first = response("catalog")
        second = dict(first, catalog_revision="pilot-2")
        seen = []

        def preview(harness, runtime, revision, *, variants, layers):
            seen.append((revision, list(variants), list(layers)))
            return [], True

        with ExitStack() as stack:
            catalog = stack.enter_context(
                patch.object(variants, "catalog", side_effect=[first, second])
            )
            stack.enter_context(patch.object(variants, "preview", side_effect=preview))
            stack.enter_context(patch("builtins.input", side_effect=["1 8", "refresh", "q"]))
            stack.enter_context(redirect_stdout(io.StringIO()))
            variant_picker.pick("codex", "sbx", {"variants": [], "layers": []})
        self.assertEqual(catalog.call_count, 2)
        self.assertEqual(seen, [
            ("pilot-1", [], []),
            ("pilot-1", ["development"], ["scraping"]),
            ("pilot-2", ["development"], ["scraping"]),
        ])
