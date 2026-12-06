"""Install the launcher and import a private profile snapshot inside an agentenv guest."""

import base64
import copy
import hashlib
import io
import json
import os
import zipfile
from pathlib import Path
from importlib.resources import files

from .harness import opencode_provider
from .providers import MissingCredential, endpoint, guest_url, resolve
from .state import directory, load, lock, save, write_text_private

# Executed by the guest's system Python before agentlaunch is on its PATH.
BOOTSTRAP = """
import base64, json, os, sys, tempfile
from pathlib import Path
packet = json.load(sys.stdin.buffer)
target = Path.home() / ".local" / "bin" / "agentlaunch"
target.parent.mkdir(parents=True, exist_ok=True)
with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
    try:
        f.write(base64.b64decode(packet["app"], validate=True))
        os.fchmod(f.fileno(), 0o755)
        f.close()
        os.replace(f.name, target)
    finally:
        Path(f.name).unlink(missing_ok=True)
sys.path.insert(0, str(target))
from launchlib.guest import import_config
import_config(packet["config"])
"""


def _archive():
    data = io.BytesIO()
    data.write(b"#!/usr/bin/env python3\n")
    with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as zip_file:
        zip_file.writestr(
            "__main__.py", "from launchlib.cli import main\nraise SystemExit(main())\n"
        )
        for file in files("launchlib").iterdir():
            if file.name.endswith(".py"):
                zip_file.writestr("launchlib/" + file.name, file.read_bytes())
    return base64.b64encode(data.getvalue()).decode()


def snapshot(config, *, sbx=False):
    """Project provider URLs and runtime-specific credentials into a guest config."""
    result = copy.deepcopy(config)
    result.pop("host_imports", None)
    result.pop("workspaces", None)  # host paths and network policy stay out of guests
    for name, spec in result["providers"].items():
        spec["url"] = guest_url(endpoint(spec), "guest")
        spec.pop("url_env", None)
        spec.pop("env_file", None)
        placeholder = spec.pop("sbx_placeholder", None)
        if sbx:
            spec.pop("api_key", None)
            key_env = spec.pop("key_env", None)
            if placeholder:
                spec["api_key"] = placeholder
                spec.setdefault("auth", "api-key" if key_env == "ANTHROPIC_API_KEY" else "bearer")
            continue
        try:
            gw = resolve(name, config)
        except MissingCredential:
            continue  # Preserve unconfigured presets for the guest's own setup.
        spec.update(api_key=gw.key, auth="api-key" if gw.api_key_header else "bearer")
        spec.pop("key_env", None)
    return result


def packet(config):
    return json.dumps({"app": _archive(), "config": config}).encode()


def _merge_group(group, current, incoming):
    previous = current["host_imports"].get(group, {})
    next_hashes = {}
    for name, item in incoming[group].items():
        digest = hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()
        if previous.get(name) != digest:
            current[group][name] = item
        next_hashes[name] = digest
    for removed in previous.keys() - next_hashes.keys():
        current[group].pop(removed, None)
    current["host_imports"][group] = next_hashes


def import_config(incoming):
    """Refresh changed host entries and preserve guest-local defaults and catalog updates."""
    path = directory() / "config.json"
    incoming = dict(incoming)
    launch = incoming.pop("guest_launch", None)
    with lock(path.with_suffix(".lock")):
        current = load() if path.exists() else copy.deepcopy(incoming)
        current.setdefault("host_imports", {})
        # The "guest" section marks this config as a sandbox's and remembers each launch.
        saved = current.setdefault("guest", {}).setdefault("launch", {})
        if launch:
            saved[launch["agent"]] = launch
        for group in ("providers", "profiles", "model_preferences"):
            _merge_group(group, current, incoming)
        save(path, current)
    provision_opencode(current)


def opencode_dir():
    """Return opencode's config directory in this guest, as the agentenv kit lays it out."""
    base = os.getenv("OPENCODE_CONFIG_DIR")
    if base:
        return Path(base)
    return Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "opencode"


def provision_opencode(config):
    """Register every provider that has a credential and a cached catalog with opencode.

    Runs on each launch, so opencode lists the same providers whichever harness started the
    guest. An agentlaunch-launched opencode still gets its own provider at launch. Providers
    without a catalog are skipped; run `agentlaunch sync NAME` on the host to cache one.
    """
    target = opencode_dir() / "opencode.json"
    if not target.is_file():
        return
    settings = json.loads(target.read_text())
    providers = settings.setdefault("providers", {})
    for name, spec in config["providers"].items():
        if not spec.get("models"):
            continue
        try:
            gw = resolve(name, config)
        except MissingCredential:
            continue
        providers[name] = opencode_provider(gw, spec["models"], gw.key)
    write_text_private(target, json.dumps(settings, indent=2) + "\n")
