"""Run a configured command in the workspace using host, Docker or Docker Sandboxes."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from .guest import BOOTSTRAP, packet
from .providers import LaunchError
from .state import directory, lock, save

ENTRY = "/opt/agentenv/docker/entrypoint.sh"
DEFAULT_KIT = Path(__file__).resolve().parents[2] / "agentenv"
MAX_SANDBOX_NAME_LENGTH = 63
# $0 is ENTRY. The INT handler keeps this wrapper alive when the harness dies of Ctrl+C.
KEEP_SHELL = 'trap : INT; "$0" "$@"; trap - INT; exec "$0" bash -l'


def sbx_path(path):
    """Translate a host path for sbx, which is a Windows .exe when run from WSL."""
    path = str(path)
    exe = shutil.which("sbx")
    if not (exe and os.path.realpath(exe).lower().endswith(".exe")):
        return path
    try:
        return subprocess.check_output(["wslpath", "-w", path], text=True).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise LaunchError(f"cannot convert {path} to a Windows path for sbx: {exc}") from exc


def entry(args, keep_shell):
    """Return the guest command, optionally falling through to Bash after the harness exits."""
    if keep_shell:
        return ["bash", "-c", KEEP_SHELL, ENTRY, *args]
    return [ENTRY, *args]


def interactive():
    return ["-it"] if sys.stdin.isatty() and sys.stdout.isatty() else ["-i"]


def workspace_network(config, ws=None):
    """Return the network mode and extra allow rules saved for a workspace (default: cwd)."""
    saved = config["workspaces"].get(ws or sbx_path(Path.cwd()), {})
    return {"network": saved.get("network", "restricted"), "allow": saved.get("allow", [])}


def resources(config, net):
    if net["network"] == "internet":
        return ["**"]
    rules = set(net["allow"])
    for spec in config["providers"].values():
        parts = urlsplit(spec["url"])
        host = parts.hostname
        if ":" in host:
            host = f"[{host}]"
        rules.add(f"{host}:{parts.port or (443 if parts.scheme == 'https' else 80)}")
    return sorted(rules)


def sandbox_inventory():
    data = subprocess.check_output(["sbx", "ls", "--json"])
    items = json.loads(data)
    if not isinstance(items, list):
        raise LaunchError("sbx ls --json returned an invalid sandbox list")
    return items


def listing(*names):
    """Find a sandbox by name, searching in the given order."""
    listed = {item["name"]: item for item in sandbox_inventory()}
    return next((listed[name] for name in names if name in listed), None)


def running_workspace_sandbox():
    workspace = sbx_path(Path.cwd())
    matches = sorted(
        item["name"]
        for item in sandbox_inventory()
        if workspace in item.get("workspaces", [])
        and str(item.get("status", "")).lower() == "running"
    )
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise LaunchError(
            f"multiple running sandboxes for {workspace}. Use --sandbox NAME ({', '.join(matches)})"
        )
    raise LaunchError(f"no running sandbox found for {workspace}. Use --sandbox NAME")


def allow_network(name, rules):
    for rule in rules:
        subprocess.run(
            ["sbx", "policy", "allow", "network", "--sandbox", name, rule], check=True
        )


def _apply_sandbox_policy(vm, record, ws, rules):
    name = vm["name"]
    state = json.loads(record.read_text()) if record.is_file() else {}
    if state.get("id") != vm["id"] or ws not in vm.get("workspaces", []):
        raise LaunchError(f"sandbox identity mismatch. Inspect with sbx inspect {name}")
    if not state["ready"]:
        allow_network(name, rules)
        save(record, {"id": vm["id"], "ready": True})


def project_slug(ws):
    """Return the lowercase slug of a workspace's final folder, for POSIX or Windows paths."""
    basename = re.split(r"[\\/]+", ws.rstrip("\\/"))[-1]
    return re.sub(r"[^a-z0-9]+", "-", basename.lower()).strip("-")


def sandbox(config, net):
    """Open the sandbox for the current workspace and network policy.

    Returns:
        The sandbox name and its guest workspace path.
    """
    kit = os.getenv("AGENTLAUNCH_KIT") or str(DEFAULT_KIT)
    if kit.startswith((".", "/", "~")):
        try:
            kit = sbx_path(Path(kit).expanduser().resolve(strict=True))
        except FileNotFoundError as exc:
            raise LaunchError(
                f"sbx kit not found: {kit}. Set AGENTLAUNCH_KIT to the agentenv kit "
                "directory or an OCI reference"
            ) from exc
    ws = sbx_path(Path.cwd())
    rules = resources(config, net)
    identity = json.dumps([ws, kit, net["network"], rules])
    digest = hashlib.sha256(identity.encode()).hexdigest()[:16]
    legacy_name = "agentlaunch-" + digest
    short = digest[:6]
    project_limit = MAX_SANDBOX_NAME_LENGTH - len("sbx--") - len(short)
    project = project_slug(ws)[:project_limit].rstrip("-") or "workspace"
    name = f"sbx-{project}-{short}"
    # Keep the record and lock keyed by the full legacy name; also reopen legacy-named sandboxes.
    record = directory() / "sandboxes" / (legacy_name + ".json")
    with lock(record.with_suffix(".lock")):
        vm = listing(name, legacy_name)
        if vm is None:
            subprocess.run(["sbx", "create", "--name", name, kit, ws], check=True)
            vm = listing(name)
            if not vm or ws not in vm.get("workspaces", []):
                raise LaunchError(f"sbx did not report the requested workspace for {name}")
            save(record, {"id": vm["id"], "ready": False})
        _apply_sandbox_policy(vm, record, ws, rules)
        mounts = vm.get("mounts", [])
        guest = next((m[len(ws) + 1 :] for m in mounts if m.startswith(ws + ":")), ws)
    return vm["name"], guest


def host(args, env):
    current = os.environ.copy()
    if args[0] == "claude" and "ANTHROPIC_BASE_URL" in env:
        for key in (
            "ANTHROPIC_API_KEY",
            "ANTHROPIC_AUTH_TOKEN",
            "CLAUDE_CODE_OAUTH_TOKEN",
            "CLAUDE_CODE_USE_BEDROCK",
            "CLAUDE_CODE_USE_VERTEX",
            "CLAUDE_CODE_USE_FOUNDRY",
        ):
            current.pop(key, None)
    os.execvpe(args[0], args, current | env)


def docker(args, env, config, keep_shell=False):
    ws = str(Path.cwd())
    if ":" in ws:
        raise LaunchError("Docker workspace paths containing a colon are unsupported")
    cmd = ["docker", "run", "--rm", "-d", "-v", ws + ":/workspace", "-w", "/workspace"]
    if sys.platform == "linux":
        cmd.extend(["--add-host", "host.docker.internal:host-gateway"])
    cmd += [os.getenv("AGENTLAUNCH_IMAGE") or "agentenv-base", "sleep", "infinity"]
    container = subprocess.check_output(cmd, text=True).strip()
    try:
        subprocess.run(
            ["docker", "exec", "-i", container, "python3", "-I", "-c", BOOTSTRAP],
            input=packet(config),
            check=True,
        )
        command = ["docker", "exec", *interactive(), "-w", "/workspace"]
        for key in env:
            command.extend(["-e", key])
        return subprocess.run(
            command + [container, *entry(args, keep_shell)], env=os.environ | env, check=False
        ).returncode
    finally:
        subprocess.run(["docker", "rm", "-f", container], stdout=subprocess.DEVNULL, check=True)


def sbx(args, config, net, keep_shell=False):
    """Run args in the sbx VM for the current workspace and the host-side network policy net."""
    name, guest = sandbox(config, net)
    subprocess.run(
        ["sbx", "exec", "-i", name, "python3", "-I", "-c", BOOTSTRAP],
        input=packet(config),
        check=True,
    )
    cmd = ["sbx", "exec", *interactive(), "-w", guest, name, *entry(args, keep_shell)]
    return subprocess.run(cmd, check=False).returncode
