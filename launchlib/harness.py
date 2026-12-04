"""Per-process harness configuration for agentenv's installed CLI versions."""

import json
import shlex
import shutil
from importlib.resources import files

from .providers import LaunchError

TIERS = ("haiku", "sonnet", "opus")
# Plugin keys make Claude install software. `agentenv install` owns that, not a launch.
PROVISIONED = ("enabledPlugins", "extraKnownMarketplaces")


def claude_baseline(kit):
    """Return agentenv's Claude settings for a launch on a host that agentenv did not provision.

    Mirrors lib/configure.mjs, so the host runs the same baseline and the same
    lib/statusline/claude.mjs as an agentenv sandbox without modifying ~/.claude. Claude's
    --settings layer outranks the user's settings.json.
    """
    if not shutil.which("node"):
        raise LaunchError("node is not on PATH, and agentenv's statusline runs on it")
    script = kit / "lib" / "statusline" / "claude.mjs"
    if not script.is_file():
        raise LaunchError(f"{script} not found. Set AGENTLAUNCH_KIT to the agentenv kit directory")
    settings = json.loads((kit / "claude" / "settings.json").read_text())
    for key in PROVISIONED:
        settings.pop(key, None)
    # Bare `node`: a version manager's per-shell path, such as fnm's, may not outlive the shell.
    settings["statusLine"] = {"type": "command", "command": f"node {shlex.quote(str(script))}"}
    return settings


def merge_settings(cmd, baseline):
    """Add the baseline to the command's --settings JSON, keeping keys the command already sets."""
    cmd = list(cmd)
    if "--settings" not in cmd:
        return [*cmd, "--settings", json.dumps(baseline)]
    value = cmd.index("--settings") + 1
    cmd[value] = json.dumps({**baseline, **json.loads(cmd[value])})
    return cmd


def claude(gw, models, model, tiers=None):
    """Build Claude's command and env; explicit tier models beat the name heuristic."""
    tiers = tiers or {}
    missing = [m for m in tiers.values() if m not in models]
    if missing:
        raise LaunchError(f"tier model {missing[0]!r} is absent. Run agentlaunch models")
    picker = {"replaceBuiltInOptions": True, "options": [{"model": m, "label": m} for m in models]}
    env = {"ANTHROPIC_BASE_URL": gw.url, "ANTHROPIC_MODEL": model}
    env["ANTHROPIC_API_KEY" if gw.api_key_header else "ANTHROPIC_AUTH_TOKEN"] = gw.key
    for tier in TIERS:
        env["ANTHROPIC_DEFAULT_" + tier.upper() + "_MODEL"] = tiers.get(tier) or next(
            (m for m in models if tier in m.lower()), model
        )
    return ["claude", "--model", model, "--settings", json.dumps({"modelPicker": picker})], env


def codex(gw, models, model):
    if gw.protocol == "anthropic":
        raise LaunchError(
            "Codex requires a Responses API. Select litellm, or set "
            "--protocol gateway for an endpoint that also serves /v1/responses."
        )
    prefix = "model_providers.agentlaunch."
    values = {
        "model_provider": "agentlaunch",
        prefix + "name": gw.name,
        prefix + "base_url": gw.url + "/v1",
        prefix + "wire_api": "responses",
    }
    if gw.api_key_header:
        values[prefix + "env_http_headers.x-api-key"] = "AGENTLAUNCH_API_KEY"
    else:
        values[prefix + "env_key"] = "AGENTLAUNCH_API_KEY"
    runner = files("launchlib").joinpath("codex_catalog.py").read_text()
    args = ["python3", "-I", "-c", runner, json.dumps(models), "--model", model]
    for name, value in values.items():
        args.extend(["-c", name + "=" + json.dumps(value)])
    return args, {"AGENTLAUNCH_API_KEY": gw.key}


def opencode(gw, models, model):
    adapter = "anthropic" if gw.protocol == "anthropic" else "openai-compatible"
    provider = {
        "name": gw.name,
        "package": "@opencode/ai/providers/" + adapter,
        "settings": {"baseURL": gw.url + "/v1", "apiKey": "{env:AGENTLAUNCH_API_KEY}"},
        "models": {m: {"name": m} for m in models},
    }
    if gw.api_key_header:
        provider["headers"] = {"x-api-key": "{env:AGENTLAUNCH_API_KEY}"}
    elif gw.protocol == "anthropic":
        provider["headers"] = {"Authorization": "Bearer {env:AGENTLAUNCH_API_KEY}"}
    config = {"model": "agentlaunch/" + model, "providers": {"agentlaunch": provider}}
    return ["opencode"], {
        "OPENCODE_CONFIG_CONTENT": json.dumps(config),
        "AGENTLAUNCH_API_KEY": gw.key,
    }


BUILD = {"claude": claude, "codex": codex, "opencode": opencode}
UNATTENDED_FLAGS = {
    "claude": "--dangerously-skip-permissions",
    "codex": "--dangerously-bypass-approvals-and-sandbox",
    "opencode": "--auto",
}


def unattended_args(agent, args, classifier=False):
    """Add the harness's unattended flag where the selected command accepts it.

    With a classifier, Claude runs in auto mode so its safety classifier reviews actions;
    --dangerously-skip-permissions would bypass that review.
    """
    if agent == "claude" and classifier:
        return args if "--permission-mode" in args else ["--permission-mode", "auto", *args]
    flag = UNATTENDED_FLAGS[agent]
    if flag in args:
        return args
    if agent != "opencode" or not args or args[0].startswith("-"):
        return [flag, *args]
    if args[:1] == ["run"]:
        return ["run", flag, *args[1:]]
    return args
