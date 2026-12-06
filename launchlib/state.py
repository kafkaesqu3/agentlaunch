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


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def write_private(prefix, text):
    """Write text to a mode-0600 file named for this process and return its path.

    The launcher execs its harness, so the PID, and the file named for it, stays with the
    harness. Files left by launches whose process has exited are removed here.
    """
    root = directory()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    for old in root.glob(f"{prefix}-*.json"):
        pid = old.stem.rpartition("-")[2]
        if pid.isdigit() and not alive(int(pid)):
            old.unlink(missing_ok=True)
    path = root / f"{prefix}-{os.getpid()}.json"
    path.unlink(missing_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
        stream.write(text)
    return path


@contextmanager
def lock(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def write_text_private(path, text):
    """Replace path with text, readable only by this user."""
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as stream:
        try:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(text)
            stream.close()
            os.replace(stream.name, path)
        finally:
            Path(stream.name).unlink(missing_ok=True)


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
        "workspaces": {},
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
