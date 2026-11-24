"""User-scoped configuration and atomic updates."""

import copy
import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .providers import PRESETS, LaunchError


def directory():
    return Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "agentlaunch"


@contextmanager
def lock(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def save(path, obj):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as stream:
        try:
            json.dump(obj, stream, indent=2)
            stream.write("\n")
            stream.close()
            os.replace(stream.name, path)
        finally:
            Path(stream.name).unlink(missing_ok=True)


def migrate(config):
    """Separate legacy harness choices from shared endpoint profiles in memory."""
    old = config["profiles"]
    selected = config["default_profile"]
    aliases = {}
    for name, profile in old.items():
        agent = profile.get("agent", "claude")
        provider = profile["provider"]
        custom = name != f"{agent}-{provider}" or profile.get("models")
        target = name if custom else provider
        if custom:
            aliases[name] = {k: v for k, v in profile.items() if k not in {"agent", "runtime"}}
        if model := profile.get("model"):
            config["model_preferences"].setdefault(agent, {})[target] = model
        if name == selected:
            config.update(default_agent=agent, default_profile=target)
    config.update(version=2, profiles=aliases)
    return config


def load():
    config = {
        "default_agent": "claude",
        "default_profile": "litellm",
        "defaults": {},
        "model_preferences": {},
        "network": "restricted",
        "allow": [],
        "providers": copy.deepcopy(PRESETS),
        "profiles": {},
    }
    path = directory() / "config.json"
    if path.exists():
        if path.stat().st_mode & 0o077:
            raise LaunchError(f"protect your provider credentials with chmod 600 {path}")
        try:
            config.update(json.loads(path.read_text()))
        except (ValueError, TypeError) as exc:
            raise LaunchError(f"invalid configuration in {path}: {exc}") from exc
    if "version" not in config:
        return migrate(config)
    if config["version"] != 2:
        raise LaunchError(f"unsupported configuration version in {path}")
    return config
