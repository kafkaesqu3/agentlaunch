"""Per-process harness configuration for agentenv's installed CLI versions."""

import json
import shlex
import shutil
from importlib.resources import files

from .providers import LaunchError
from .state import write_private

TIERS = ("haiku", "sonnet", "opus")
# Credentials and cloud-provider switches that a launch with its own endpoint must not inherit.
CREDENTIALS = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
)
# Model variables that name a gateway's models, which Anthropic's own API does not serve.
MODEL_PINS = ("ANTHROPIC_MODEL", *(f"ANTHROPIC_DEFAULT_{tier.upper()}_MODEL" for tier in TIERS))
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


def routing_settings(env):
    """Return settings that pin this launch's routing above the user's settings.json.

    Claude applies a settings env block over the process environment, so an ANTHROPIC_BASE_URL
    pinned in ~/.claude/settings.json beats the launcher's. The same keys in --settings outrank
    it. Credential variables this launch does not set are blanked, so a pinned token cannot
    reach the new endpoint.
    """
    if not env:
        return {}
    return {"env": {**{key: "" for key in CREDENTIALS if key not in env}, **env}}


def combine(*layers):
    """Merge settings layers, later ones winning, with env blocks merged key by key."""
    merged = {}
    for layer in layers:
        env = {**merged.get("env", {}), **layer.get("env", {})}
        merged.update(layer)
        if env:
            merged["env"] = env
    return merged


def apply_settings(cmd, overlay):
    """Pass the overlay to Claude beneath any --settings JSON the command already carries.

    Settings that hold a credential go in a private file, because argv is visible to other users.
    """
    cmd = list(cmd)
    if not overlay:
        return cmd
    own = {}
    if "--settings" in cmd:
        at = cmd.index("--settings")
        own = json.loads(cmd[at + 1])
        del cmd[at : at + 2]
    settings = combine(overlay, own)
    value = json.dumps(settings)
    if any(settings.get("env", {}).get(key) for key in CREDENTIALS):
        value = str(write_private("claude", value))
    return [*cmd, "--settings", value]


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


def claude_oauth(url, model=None):
    """Build Claude's command for its OAuth login against url, with no API key.

    The --settings env sets the endpoint and blanks every API credential and model pin, so
    values pinned in ~/.claude/settings.json for a gateway reach neither Anthropic nor the model
    picker. CLAUDE_CODE_OAUTH_TOKEN stays, since it is the OAuth login. Nothing here is secret,
    so the JSON travels inline.
    """
    blanks = [*(key for key in CREDENTIALS if key != "CLAUDE_CODE_OAUTH_TOKEN"), *MODEL_PINS]
    env = {**dict.fromkeys(blanks, ""), "ANTHROPIC_BASE_URL": url}
    cmd = ["claude", *(["--model", model] if model else []), "--settings", json.dumps({"env": env})]
    return cmd, {}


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


def opencode_provider(gw, models, key):
    """Return opencode's provider entry for a gateway; key is a literal or an {env:VAR} ref."""
    adapter = "anthropic" if gw.protocol == "anthropic" else "openai-compatible"
    provider = {
        "name": gw.name,
        "package": "@opencode/ai/providers/" + adapter,
        "settings": {"baseURL": gw.url + "/v1", "apiKey": key},
        "models": {m: {"name": m} for m in models},
    }
    if gw.api_key_header:
        provider["headers"] = {"x-api-key": key}
    elif gw.protocol == "anthropic":
        provider["headers"] = {"Authorization": "Bearer " + key}
    return provider


def opencode(gw, models, model):
    provider = opencode_provider(gw, models, "{env:AGENTLAUNCH_API_KEY}")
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
