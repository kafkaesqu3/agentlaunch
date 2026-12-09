"""Run a configured command in the workspace using host, Docker or Docker Sandboxes."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import NamedTuple
from urllib.parse import urlsplit

from .guest import BOOTSTRAP, packet
from .harness import CREDENTIALS
from .providers import LaunchError
from .state import directory, lock, save

ENTRY = "/opt/agentenv/docker/entrypoint.sh"
DEFAULT_KIT = Path(__file__).resolve().parents[2] / "agentenv"
MAX_SANDBOX_NAME_LENGTH = 63
DEFAULT_NETWORK_ALLOW = (
    "100.111.157.51",
    "100.85.107.118",
    "100.85.107.118:8080",
    "mcp.exa.ai:443",
    "models.opencode.ai:443",
    "mother.taild22c7.ts.net:4000",
    "opencode.ai:443",
    "releases.astral.sh:443",
)
# $0 is ENTRY. The INT handler keeps this wrapper alive when the harness dies of Ctrl+C.
KEEP_SHELL = 'trap : INT; "$0" "$@"; trap - INT; exec "$0" bash -l'


def kit_dir():
    """Return the local agentenv kit directory that host launches read Claude's baseline from."""
    kit = os.getenv("AGENTLAUNCH_KIT") or str(DEFAULT_KIT)
    if not kit.startswith((".", "/", "~")):
        raise LaunchError(f"AGENTLAUNCH_KIT {kit} is an OCI reference, not a local kit directory")
    return Path(kit).expanduser().resolve(strict=True)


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
    rules = set(DEFAULT_NETWORK_ALLOW).union(net["allow"])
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


# Runs in a guest: counts saved conversations per harness and finds the newest one's mtime.
CONVERSATION_SCAN = """
import json, os, sqlite3
from pathlib import Path
home = Path.home()
data = Path(os.getenv("XDG_DATA_HOME") or home / ".local" / "share")
found = {}
def files(root, pattern):
    return [p.stat().st_mtime for p in Path(root).glob(pattern) if p.is_file()]
found["claude"] = files(home / ".claude" / "projects", "*/*.jsonl")
found["codex"] = files(Path(os.getenv("CODEX_HOME") or home / ".codex") / "sessions", "**/*.jsonl")
found["opencode"] = files(data / "opencode" / "storage" / "session", "*/*.json")
db = data / "opencode" / "opencode.db"
if db.is_file():
    try:
        rows = sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute(
            "select time_updated from session").fetchall()
        found["opencode"] += [row[0] / 1000 for row in rows]
    except sqlite3.Error:
        pass
print(json.dumps({k: [len(v), max(v)] for k, v in found.items() if v}))
"""


def saved_conversations(name):
    """Return {harness: (count, newest mtime)} for conversations saved inside sandbox name.

    Starts the sandbox if it is stopped, and stops it again afterwards. Returns {} when the
    sandbox cannot be inspected.
    """
    was_stopped = str((listing(name) or {}).get("status", "")).lower() == "stopped"
    try:
        out = subprocess.run(
            ["sbx", "exec", name, "python3", "-I", "-c", CONVERSATION_SCAN],
            capture_output=True,
            text=True,
            check=False,
        )
        found = json.loads(out.stdout.strip().splitlines()[-1]) if out.returncode == 0 else {}
    except (ValueError, IndexError, OSError):
        found = {}
    finally:
        if was_stopped:
            subprocess.run(["sbx", "stop", name], capture_output=True, check=False)
    return {harness: tuple(stats) for harness, stats in found.items()}


def warn_other_sandboxes(new_name, workspace):
    """Warn about older sandboxes of this workspace that hold saved agent conversations.

    A config change creates a fresh sandbox, leaving the old VM's history behind. Prints
    nothing when no other sandbox of the workspace holds a saved conversation.
    """
    lines = []
    for item in sandbox_inventory():
        if item["name"] == new_name or workspace not in item.get("workspaces", []):
            continue
        saved = saved_conversations(item["name"])
        if not saved:
            continue
        lines.append(f"  {item['name']} ({item.get('status', 'unknown')})")
        for harness, (count, newest) in sorted(saved.items()):
            when = datetime.fromtimestamp(newest).strftime("%Y-%m-%d %H:%M")
            lines.append(f"    {harness}: {count} conversation(s), latest {when}")
    if lines:
        warn(
            f"created {new_name}; other sandboxes for this workspace hold saved conversations "
            "this one lacks. Reopen one with --sbx NAME, or remove it with sbx rm:\n"
            + "\n".join(lines)
        )


def allow_network(name, rules, *, quiet=False):
    for rule in rules:
        subprocess.run(
            ["sbx", "policy", "allow", "network", "--sandbox", name, rule],
            stdout=subprocess.DEVNULL if quiet else None,
            check=True,
        )


def _apply_sandbox_policy(vm, record, ws, rules, *, expected_kit=None):
    name = vm["name"]
    state = json.loads(record.read_text()) if record.is_file() else {}
    if state.get("id") != vm["id"] or ws not in vm.get("workspaces", []):
        raise LaunchError(f"sandbox identity mismatch. Inspect with sbx inspect {name}")
    if expected_kit and state.get("kit") != expected_kit:
        raise LaunchError(f"{name} has a different or unknown kit; use another sandbox name")
    if not state["ready"]:
        allow_network(name, rules, quiet=True)
        save(record, {**state, "ready": True})


class Worktree(NamedTuple):
    """A linked Git worktree, which sbx runs on a clone of its main checkout."""

    main: Path
    branch: str
    subdir: Path
    mount: str = ""  # Guest path of sbx's read-only mount of the main checkout.


def warn(message):
    print(f"agentlaunch: {message}", file=sys.stderr)


def git(path, *args):
    return subprocess.check_output(
        ["git", "-C", str(path), *args], text=True, stderr=subprocess.DEVNULL
    ).strip()


def linked_worktree(path):
    """Describe path's linked Git worktree, or return None for other folders.

    A linked worktree keeps its repository in the main checkout's .git folder, which a
    workspace bind mount cannot reach, so sbx runs it on a clone of the main checkout.
    """
    paths = ("--path-format=absolute", "--git-dir", "--git-common-dir", "--show-toplevel")
    try:
        git_dir, common_dir, top = git(path, "rev-parse", *paths).splitlines()
    except (OSError, subprocess.CalledProcessError, ValueError):
        return None
    if Path(git_dir) == Path(common_dir):
        return None
    first = git(path, "worktree", "list", "--porcelain").split("\n\n")[0].splitlines()
    if "bare" in first:
        raise LaunchError(f"{top} is a worktree of a bare repository, which sbx cannot clone")
    try:
        branch = git(path, "symbolic-ref", "--short", "-q", "HEAD")
    except subprocess.CalledProcessError as exc:
        raise LaunchError(
            f"worktree {top} has a detached HEAD. Check out a branch before launching in sbx"
        ) from exc
    main = Path(first[0].removeprefix("worktree "))
    return Worktree(main, branch, Path(path).resolve().relative_to(Path(top).resolve()))


def mount_spec(spec):
    """Resolve the host path of an sbx workspace spec, PATH[:GUEST_PATH][:ro]."""
    host, sep, rest = spec.partition(":")
    if not host:
        raise LaunchError(f"invalid --mount {spec!r}: expected PATH[:GUEST_PATH][:ro]")
    try:
        resolved = Path(host).expanduser().resolve(strict=True)
    except FileNotFoundError as exc:
        raise LaunchError(f"--mount path not found: {host}") from exc
    return sbx_path(resolved) + sep + rest


def project_slug(ws):
    """Return the lowercase slug of a workspace's final folder, for POSIX or Windows paths."""
    basename = re.split(r"[\\/]+", ws.rstrip("\\/"))[-1]
    return re.sub(r"[^a-z0-9]+", "-", basename.lower()).strip("-")


def sandbox_name(value):
    """Validate a user-chosen sandbox name."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]*", value) or len(value) > MAX_SANDBOX_NAME_LENGTH:
        raise LaunchError(
            f"invalid sandbox name {value!r}. Use lowercase letters, digits, '-', '_' or '.', "
            f"starting with a letter or digit, up to {MAX_SANDBOX_NAME_LENGTH} characters"
        )
    return value


def sandbox(config, net, mounts=(), custom=None, *, workload=None):
    """Open the sandbox for the current workspace, network policy and extra mounts.

    A custom name selects (creating if needed) the sandbox with that name, whatever its
    network policy or mounts; the policy is applied once, when the sandbox is created.

    Mounts can only be set when sbx creates the VM, so they select a distinct VM.

    A linked Git worktree gets a sandbox running on a private clone of its main checkout.

    Returns:
        The sandbox name, its guest workspace path and the linked worktree, if any.
    """
    kit = workload or os.getenv("AGENTLAUNCH_KIT") or str(DEFAULT_KIT)
    if kit.startswith((".", "/", "~")):
        try:
            kit = sbx_path(Path(kit).expanduser().resolve(strict=True))
        except FileNotFoundError as exc:
            raise LaunchError(
                f"sbx kit not found: {kit}. Set AGENTLAUNCH_KIT to the agentenv kit "
                "directory or an OCI reference"
            ) from exc
    ws = sbx_path(Path.cwd())
    mounts = [mount_spec(m) for m in mounts]
    worktree = linked_worktree(Path.cwd())
    # sbx reports a clone sandbox's workspace as the main checkout it cloned.
    source = sbx_path(worktree.main) if worktree else ws
    rules = resources(config, net)
    parts = [ws, kit, net["network"], rules, *([sorted(mounts)] if mounts else [])]
    identity = json.dumps(parts + ["clone"] if worktree else parts)
    digest = hashlib.sha256(identity.encode()).hexdigest()[:16]
    legacy_name = "agentlaunch-" + digest
    short = digest[:6]
    project_limit = MAX_SANDBOX_NAME_LENGTH - len("sbx--") - len(short)
    project = project_slug(ws)[:project_limit].rstrip("-") or "workspace"
    name = f"sbx-{project}-{short}"
    lookup = (name, legacy_name)
    if custom:
        name = sandbox_name(custom)
        legacy_name = "named-" + name
        lookup = (name,)
    # Keep the record and lock keyed by the full legacy name; also reopen legacy-named sandboxes.
    record = directory() / "sandboxes" / (legacy_name + ".json")
    with lock(record.with_suffix(".lock")):
        vm = listing(*lookup)
        if vm is None:
            clone = ["--clone"] if worktree else []
            subprocess.run(["sbx", "create", "--name", name, *clone, kit, source, *mounts], check=True)
            vm = listing(name)
            if not vm or source not in vm.get("workspaces", []):
                raise LaunchError(f"sbx did not report the requested workspace for {name}")
            save(record, {"id": vm["id"], "ready": False, "kit": kit})
            warn_other_sandboxes(vm["name"], source)
        expected_kit = kit if custom and (workload or os.getenv("AGENTLAUNCH_KIT")) else None
        _apply_sandbox_policy(vm, record, source, rules, expected_kit=expected_kit)
        mounts = vm.get("mounts", [])
        if worktree:
            prefix = source + ":"
            found = [m[len(prefix) :].split(":")[0] for m in mounts if m.startswith(prefix)]
            if not found:
                raise LaunchError(f"sbx did not report the read-only mount of {source} in {name}")
            worktree = worktree._replace(mount=found[0])
            guest = clone_root(vm["name"], worktree.mount)
        else:
            guest = next((m[len(ws) + 1 :] for m in mounts if m.startswith(ws + ":")), source)
    return vm["name"], guest, worktree


def clone_root(name, mount):
    """Ask Git for the workspace root from sbx's default guest working directory."""
    error = f"cannot locate the writable clone in sandbox {name}. Inspect it with: sbx exec -it {name} bash"
    try:
        output = subprocess.check_output(
            ["sbx", "exec", name, "git", "rev-parse", "--show-toplevel"], text=True
        )
    except subprocess.CalledProcessError as exc:
        raise LaunchError(error) from exc
    root = PurePosixPath(output.rstrip("\n"))
    if not root.is_absolute() or root.is_relative_to(mount):
        raise LaunchError(error)
    return root.as_posix()


def host(args, env):
    current = os.environ.copy()
    if args[0] == "claude" and "ANTHROPIC_BASE_URL" in env:
        for key in CREDENTIALS:
            current.pop(key, None)
    os.execvpe(args[0], args, current | env)


def docker(args, env, config, keep_shell=False, *, image=None):
    ws = str(Path.cwd())
    if ":" in ws:
        raise LaunchError("Docker workspace paths containing a colon are unsupported")
    cmd = ["docker", "run", "--rm", "-d", "-v", ws + ":/workspace", "-w", "/workspace"]
    if sys.platform == "linux":
        cmd.extend(["--add-host", "host.docker.internal:host-gateway"])
    cmd += [image or os.getenv("AGENTLAUNCH_IMAGE") or "agentenv-base", "sleep", "infinity"]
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


# sbx copies the host's origin URL into the clone, so fetch the host's branches from its
# read-only mount through a separate "host" remote instead.
CLONE_CHECKOUT = """set -e
git remote add host "$2" 2>/dev/null || git remote set-url host "$2"
git fetch -q host
if git show-ref -q --verify "refs/heads/$1"; then git switch -q "$1"
else git switch -q -c "$1" "host/$1"; fi
git branch -q --set-upstream-to "host/$1"
git config user.name "$3"
git config user.email "$4"
"""


def host_identity():
    """Return the host's Git user.name and user.email for commits made in the sandbox.

    Without them, sbx guests commit as the sandbox user and hostname, which exposes the agent.
    """
    try:
        return [git(Path.cwd(), "config", key) for key in ("user.name", "user.email")]
    except subprocess.CalledProcessError as exc:
        raise LaunchError(
            "set git user.name and user.email on the host so sandbox commits use your "
            "identity, for example: git config --global user.email you@example.com"
        ) from exc


def prepare_clone(name, guest, worktree):
    """Check out the worktree's branch in the sandbox clone, updated from the host."""
    identity = host_identity()
    if git(Path.cwd(), "status", "--porcelain", "--untracked-files=no"):
        warn("uncommitted changes in this worktree are not copied into the sandbox")
    base = ["sbx", "exec", "-w", guest, name]
    try:
        script = [*base, "sh", "-c", CLONE_CHECKOUT, "sh", worktree.branch, worktree.mount, *identity]
        subprocess.run(script, check=True)
    except subprocess.CalledProcessError as exc:
        raise LaunchError(
            f"cannot check out {worktree.branch} in the clone in sandbox {name}. "
            f"Inspect it with: sbx exec -it -w {guest} {name} bash"
        ) from exc
    merge = [*base, "git", "merge", "-q", "--ff-only", "host/" + worktree.branch]
    if subprocess.run(merge, check=False).returncode:
        warn(f"{worktree.branch} in sandbox {name} has diverged from the host; not updated")


def sync_worktree(name, worktree):
    """Fast-forward the host worktree to the agent's commits on its branch."""
    remote = "sandbox-" + name
    ref = f"{remote}/{worktree.branch}"
    if subprocess.run(["git", "fetch", "-q", remote], check=False).returncode:
        warn(f"could not fetch the agent's commits. Retry with: git fetch {remote}")
        return
    if subprocess.run(["git", "merge", "-q", "--ff-only", ref], check=False).returncode:
        warn(f"could not fast-forward {worktree.branch}; the agent's commits are in {ref}")


def sbx(args, config, net, keep_shell=False, mounts=(), name=None, *, workload=None):
    """Run args in the sbx VM for the current workspace, network policy net and extra mounts."""
    if not shutil.which("sbx"):
        warn("sbx is not installed or not on PATH; install Docker sbx to launch sandboxes")
    name, guest, worktree = sandbox(config, net, mounts, name, workload=workload)
    subprocess.run(
        ["sbx", "exec", "-i", name, "python3", "-I", "-c", BOOTSTRAP],
        input=packet(config),
        check=True,
    )
    workdir = guest
    if worktree:
        prepare_clone(name, guest, worktree)
        workdir = (PurePosixPath(guest) / worktree.subdir.as_posix()).as_posix()
    cmd = ["sbx", "exec", *interactive(), "-w", workdir, name, *entry(args, keep_shell)]
    code = subprocess.run(cmd, check=False).returncode
    if worktree:
        sync_worktree(name, worktree)
    return code
