"""Edit named profiles and providers while preserving independent updates."""

import os
import re
import sys
from pathlib import Path

from .harness import TIERS
from .providers import (
    LaunchError,
    MissingCredential,
    base,
    discover,
    filter_openrouter_models,
    model_ids,
    resolve,
)
from .runtime import allow_network, running_workspace_sandbox, sbx_path
from .state import directory, load, lock, save


def identifier(name):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", name):
        raise LaunchError("choose a name containing letters, numbers, _ or -")
    return name


def check_provider(name, config):
    if name != "native" and name not in config["providers"]:
        raise LaunchError(f"unknown profile or provider {name!r}. Run agentlaunch profiles")


def set_models(target, models):
    if models is None:
        return
    clean = model_ids([{"id": m} for m in models]) if models else []
    if len(clean) != len(set(models)):
        raise LaunchError("one or more model IDs are invalid")
    target["models"] = clean


def set_classifier(target, classifier):
    """Save a classifier model ID on a provider or profile; an empty string clears it."""
    if classifier is None:
        return
    if classifier:
        target["classifier"] = model_ids([{"id": classifier}])[0]
    else:
        target.pop("classifier", None)


def set_oauth(args, spec):
    """Switch a provider to Claude's OAuth login: no stored key, and a fixed endpoint.

    The endpoint stops following its URL variable, so an ambient ANTHROPIC_BASE_URL cannot send
    the login to another host.
    """
    if args.key_env or args.key_stdin or args.env_file or args.sbx_placeholder:
        raise LaunchError("--auth oauth uses Claude's own login and takes no key option")
    for key in ("key_env", "api_key", "env_file", "sbx_placeholder", "url_env"):
        spec.pop(key, None)
    spec["auth"] = "oauth"


def set_auth(args, spec):
    if args.auth == "oauth":
        return set_oauth(args, spec)
    if args.key_env:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", args.key_env):
            raise LaunchError("--key-env must name an environment variable")
        spec["key_env"] = args.key_env
        spec.pop("api_key", None)
    if args.env_file:
        spec["env_file"] = str(Path(args.env_file).expanduser().resolve(strict=True))
    if args.key_stdin:
        key = sys.stdin.read().rstrip("\r\n")
        if not key or any(c in key for c in "\r\n\0"):
            raise LaunchError("--key-stdin requires a single non-empty line")
        spec["api_key"] = key
        spec.pop("env_file", None)
    if args.auth:
        spec["auth"] = args.auth
    if args.sbx_placeholder:
        if not re.fullmatch(r"sbx-cs-[A-Za-z0-9_-]+", args.sbx_placeholder):
            raise LaunchError("--sbx-placeholder requires a generated sbx-cs- placeholder")
        spec["sbx_placeholder"] = args.sbx_placeholder


def provider(args, config):
    name = identifier(args.name)
    if name == "native" or name in config["profiles"]:
        raise LaunchError(f"{name!r} is already reserved for a profile or native login")
    spec = config["providers"].setdefault(name, {})
    if args.url:
        spec["url"] = base(args.url)
        spec.pop("url_env", None)
        spec.pop("models", None)
    if args.protocol:
        spec["protocol"] = args.protocol
    set_auth(args, spec)
    set_classifier(spec, args.classifier)
    set_models(spec, args.models)
    keyed = spec.get("auth") == "oauth" or spec.get("key_env") or spec.get("api_key")
    if "url" not in spec or not keyed:
        raise LaunchError(
            "new providers require --url and one of --key-env, --key-stdin or --auth oauth"
        )


def profile(args, config):
    name = identifier(args.name)
    if name == "native":
        raise LaunchError(
            "'native' is the built-in profile for harness login and cannot be edited. "
            "Select it with agentlaunch use native, or choose another name for a new profile"
        )
    if name in config["providers"]:
        raise LaunchError(
            f"{name!r} is the built-in profile of provider {name!r}. Edit it with "
            f"agentlaunch provider {name}, select it with agentlaunch use {name}, "
            "or choose another name for a new profile"
        )
    item = config["profiles"].setdefault(name, {})
    if args.provider and args.provider != item.get("provider"):
        item.pop("models", None)
        item.pop("model", None)
        item.pop("tiers", None)
        item.pop("classifier", None)
    for key in ("provider", "model"):
        if value := getattr(args, key):
            item[key] = value
    for tier in TIERS:
        if value := getattr(args, tier):
            item.setdefault("tiers", {})[tier] = value
    set_classifier(item, args.classifier)
    if "provider" not in item:
        raise LaunchError("new profiles require --provider")
    check_provider(item["provider"], config)
    set_models(item, args.models)
    if item.get("models") and item.get("model") and item["model"] not in item["models"]:
        raise LaunchError("profile default --model must be listed in --models")
    if item.get("models") and not set(item.get("tiers", {}).values()) <= set(item["models"]):
        raise LaunchError("profile tier models must be listed in --models")
    return item


def use(args, config):
    provider_name(config, args.name)
    config["default_profile"] = args.name


def set_default(args, config):
    provider_name(config, args.profile)
    config["defaults"][args.agent] = args.profile


def network_rules(args):
    for rule in args.allow:
        if not re.fullmatch(r"[A-Za-z0-9*.?:/\[\]_-]+", rule) or rule.startswith("-"):
            raise LaunchError("invalid --allow host or port")
    return sorted(set(args.allow))


def network(args, config):
    if args.sandbox is not None:
        raise LaunchError("--sandbox requires network allow")
    ws = sbx_path(Path.cwd())
    config["workspaces"][ws] = {"network": args.mode, "allow": network_rules(args)}


def provider_name(config, name):
    selected = name or config["default_profile"]
    if selected in config["profiles"]:
        return config["profiles"][selected]["provider"]
    check_provider(selected, config)
    return selected


def sync(args, config):
    name = provider_name(config, args.name or args.profile)
    if name == "native":
        raise LaunchError("native catalogs are managed by the harness")
    models = filter_openrouter_models(discover(resolve(name, config)), name)
    config["providers"][name]["models"] = models
    return f"{name}: {len(models)} models"


def refresh_catalogs(names):
    """Re-fetch and save each named provider's catalog before a launch.

    A provider without a credential keeps its cached catalog silently; an unreachable one
    keeps it with a warning, since the model picker may then be stale.
    """
    with lock(directory() / "config.lock"):
        config = load()
        changed = False
        for name in names:
            spec = config["providers"].get(name)
            if not spec or spec.get("auth") == "oauth":
                continue
            try:
                models = filter_openrouter_models(discover(resolve(name, config)), name)
            except MissingCredential:
                continue
            except LaunchError as exc:
                print(f"agentlaunch: {name} catalog not refreshed, using cache. {exc}",
                      file=sys.stderr)
                continue
            if models != spec.get("models"):
                spec["models"] = models
                changed = True
        if changed:
            save(directory() / "config.json", config)


EDIT = {
    "provider": provider,
    "profile": profile,
    "use": use,
    "set": set_default,
    "network": network,
    "sync": sync,
    "update": sync,
}


def update(args):
    if args.command == "network" and args.mode == "allow":
        rules = network_rules(args)
        if not rules:
            raise LaunchError("network allow requires at least one --allow HOST[:PORT]")
        name = running_workspace_sandbox() if args.sandbox is None else args.sandbox
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
            raise LaunchError("network allow requires a valid sandbox name")
        allow_network(name, rules)
        return 0
    with lock(directory() / "config.lock"):
        config = load()
        result = EDIT[args.command](args, config)
        save(directory() / "config.json", config)
    if args.command in {"sync", "update"}:
        print(result)
    return 0


def profile_summary(config, name, width, provider_width):
    """Return a profile's lines for `profiles`: its provider and models, then the
    default model, tier pins and classifier a launch would use, provider values included."""
    mark = "*" if config["default_profile"] == name else " "
    harnesses = [agent for agent, selected in config["defaults"].items() if selected == name]
    suffix = "".join(f"  {agent} default" for agent in harnesses)
    if name == "native":
        return [f"{mark} {name:<{width}}harness login{suffix}"]
    profile = config["profiles"].get(name, {})
    provider = config["providers"][profile.get("provider", name)]
    models = profile.get("models") or provider.get("models")
    if models:
        source = "shortlist" if profile.get("models") else "catalog"
        count = f"{len(models)} model{'s' * (len(models) != 1)} ({source})"
    else:
        count = "no saved catalog"
    lines = [f"{mark} {name:<{width}}provider {profile.get('provider', name):<{provider_width}}{count}{suffix}"]
    details = {"model": profile.get("model")}
    details |= provider.get("tiers", {}) | profile.get("tiers", {})
    details["classifier"] = profile.get("classifier") or provider.get("classifier")
    lines += [f"      {key:<12}{value}" for key, value in details.items() if value]
    return lines


def show(config, command):
    if command == "profiles":
        names = [*config["providers"], *config["profiles"], "native"]
        width = max(map(len, names)) + 2
        provider_width = max(map(len, config["providers"]), default=0) + 2
        for name in names:
            print(*profile_summary(config, name, width, provider_width), sep="\n")
    else:
        for name, spec in config["providers"].items():
            url = os.getenv(spec.get("url_env", "")) or spec["url"]
            source = "stored key" if spec.get("api_key") else spec.get("key_env", "")
            if spec.get("auth") == "oauth":
                source = "Claude OAuth login"
            print(name, url, source, sep="\t")
        print("native\tHarness or sbx kit login")
    return 0
