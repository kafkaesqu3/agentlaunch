"""Command-line interface for launching and configuring agent runtimes."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from . import guest, runtime, variant_picker, variants
from .configure import EDIT, provider_name, refresh_catalogs, show, update
from .harness import (
    BUILD,
    TIERS,
    apply_settings,
    claude,
    claude_baseline,
    claude_oauth,
    combine,
    routing_settings,
    unattended_args,
)
from .providers import (
    LaunchError,
    MissingCredential,
    choose,
    discover,
    endpoint,
    resolve,
)
from .state import load

LAUNCH_TARGETS = (*BUILD, "shell")


class SbxAction(argparse.Action):
    """Select the sbx runtime, optionally naming the sandbox to create or reuse."""

    def __call__(self, parser, namespace, values, option_string=None):
        namespace.runtime = "sbx"
        namespace.sandbox_name = values


def parser():
    cli = argparse.ArgumentParser(
        prog="agentlaunch",
        description="Launch Claude, Codex or OpenCode, or open Bash in sbx or Docker.",
        epilog="Example: agentlaunch claude --sbx --profile litellm. "
        "Place harness or Bash arguments after --.",
    )
    commands = cli.add_subparsers(dest="command")

    def add_command(name, *, help, **kwargs):
        """Add a subcommand whose own --help repeats its summary."""
        description = help[0].upper() + help[1:] + "."
        return commands.add_parser(name, help=help, description=description, **kwargs)

    launch = add_command("launch", help="start a harness or open Bash")
    launch.add_argument("target", choices=LAUNCH_TARGETS, nargs="?")
    launch.add_argument("--agent", choices=BUILD, help=argparse.SUPPRESS)
    where = launch.add_mutually_exclusive_group()
    where.add_argument(
        "--host",
        dest="runtime",
        action="store_const",
        const="host",
        help="run the harness on the current machine",
    )
    where.add_argument(
        "--sbx",
        nargs="?",
        const=None,
        default=argparse.SUPPRESS,
        action=SbxAction,
        metavar="NAME",
        help="run in a persistent workspace microVM (default outside a sandbox); "
        "give NAME to create or reuse a sandbox by that name",
    )
    where.add_argument(
        "--docker",
        dest="runtime",
        action="store_const",
        const="docker",
        help="run in a disposable Docker container",
    )
    where.add_argument("--runtime", choices=("host", "docker", "sbx"))
    launch.set_defaults(runtime=None, sandbox_name=None)
    permissions = launch.add_mutually_exclusive_group()
    permissions.add_argument(
        "--check-permissions", action="store_true", help="keep normal harness permissions in sbx"
    )
    permissions.add_argument(
        "--yolo",
        "--skip-permissions",
        dest="skip_permissions",
        action="store_true",
        help="run the harness without permission prompts (default in sbx)",
    )
    launch.add_argument(
        "--internet", action="store_true", help="allow broad sbx network access for this launch"
    )
    launch.add_argument(
        "--mount",
        action="append",
        default=[],
        metavar="PATH[:GUEST][:ro]",
        help="mount an extra host folder in the sbx VM; applies only when the VM is created "
        "and selects a distinct VM (repeatable)",
    )
    launch.add_argument("--profile", "--provider", dest="profile", help="endpoint profile")
    launch.add_argument("--model", help="one-launch model override")
    variant_picker.add_commands(add_command)
    variant_picker.selection_arguments(launch)
    use = add_command("use", help="save the common fallback profile")
    use.add_argument("name", metavar="PROFILE")
    assign = add_command("set", help="save a harness default on this machine")
    assign.add_argument("agent", choices=BUILD)
    assign.add_argument("--profile", required=True)
    provider = add_command("provider", help="add or update a named endpoint")
    provider.add_argument("name")
    provider.add_argument("--url", help="base URL, including any deployment path prefix")
    auth = provider.add_mutually_exclusive_group()
    auth.add_argument("--key-env", help="environment variable holding the provider credential")
    provider.add_argument(
        "--classifier",
        metavar="MODEL",
        help="Claude model this gateway serves for the auto-mode safety classifier "
        "(claude unattended launches use auto mode); '' clears",
    )
    provider.add_argument("--env-file", help="fallback KEY=VALUE file for this provider")
    provider.add_argument(
        "--protocol",
        choices=("gateway", "anthropic"),
        help="gateway serves OpenAI-compatible APIs and Anthropic Messages",
    )
    provider.add_argument(
        "--models",
        nargs="*",
        metavar="ID",
        help="pin models in order, or omit IDs to restore discovery",
    )
    auth.add_argument("--key-stdin", action="store_true", help="save an API key from stdin")
    provider.add_argument(
        "--auth",
        choices=("bearer", "api-key", "oauth"),
        help="authentication header, or oauth for Claude's own login with no key",
    )
    provider.add_argument("--sbx-placeholder", help="generated sbx-cs- placeholder for sbx launches")
    p = add_command("profile", help="create or update a named launch profile")
    p.add_argument("name")
    p.add_argument("--model", help="default model for this profile")
    p.add_argument("--provider")
    for tier in TIERS:
        p.add_argument(f"--{tier}", help=f"model for Claude's {tier} tier in this profile")
    p.add_argument(
        "--classifier",
        metavar="MODEL",
        help="override the provider's auto-mode classifier model for this profile; '' clears",
    )
    p.add_argument("--models", nargs="*", help="profile picker shortlist, empty uses full catalog")
    add_command("profiles", help="list profiles and mark the default")
    sync = add_command("update", aliases=["sync"], help="refresh the saved model catalog")
    sync.add_argument("--profile")
    sync.add_argument("name", nargs="?", help="profile or provider (default: active profile)")
    add_command("providers", help="list named provider endpoints")
    models = add_command("models", help="list selectable models from a provider")
    models.add_argument("name", nargs="?")
    models.add_argument("--profile")
    net = add_command("network", help="save or update sbx network rules")
    net.add_argument("mode", choices=("restricted", "internet", "allow"))
    net.add_argument(
        "--sandbox", metavar="NAME",
        help="existing sandbox to update (allow mode defaults to the sole running workspace sandbox)",
    )
    net.add_argument(
        "--allow",
        action="append",
        default=[],
        metavar="HOST[:PORT]",
        help="extra sbx network allow rule (repeatable)",
    )
    return cli


def native(agent, mode, model):
    args = [agent]
    if model and agent != "opencode":
        args += ["--model", model]
    if model and agent == "opencode":
        env = {"OPENCODE_CONFIG_CONTENT": json.dumps({"model": model})}
    else:
        env = {}
    if mode == "docker":
        keys = {
            "claude": ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"),
            "codex": ("OPENAI_API_KEY",),
            "opencode": ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"),
        }
        env.update({k: os.environ[k] for k in keys[agent] if os.getenv(k)})
        if not any(k in env for k in keys[agent]):
            raise LaunchError(
                f"export a native {agent} credential for Docker: {', '.join(keys[agent])}"
            )
        if agent == "codex":
            args += [
                "-c",
                'model_provider="agentlaunch_openai"',
                "-c",
                'model_providers.agentlaunch_openai.name="OpenAI"',
                "-c",
                'model_providers.agentlaunch_openai.base_url="https://api.openai.com/v1"',
                "-c",
                'model_providers.agentlaunch_openai.env_key="OPENAI_API_KEY"',
            ]
    return args, env


def local_command(config, selected, agent, model, explicit=False):
    """Build the host command and env, falling back to the harness login without a credential.

    An explicitly chosen profile fails instead: the harness login may use another endpoint.
    """
    name = provider_name(config, selected)
    profile = config["profiles"].get(selected, {})
    preferred = config["model_preferences"].get(agent, {}).get(selected)
    model = model or profile.get("model") or preferred
    if name == "native":
        return native(agent, "host", model)
    spec = config["providers"][name]
    if spec.get("auth") == "oauth":
        # The login is Claude's own, so there is no credential to be missing.
        if agent != "claude":
            raise LaunchError(f"{name} uses Claude's OAuth login. Only claude can launch with it.")
        return claude_oauth(endpoint(spec), model)
    try:
        gw = resolve(name, config)
    except MissingCredential as exc:
        if explicit:
            raise LaunchError(
                f"{exc} Not using the harness's own login, which may route to another endpoint."
            ) from exc
        print(f"agentlaunch: {exc} Continuing with the harness's own login.", file=sys.stderr)
        return native(agent, "host", model)
    models = profile.get("models") or config["providers"][name].get("models") or discover(gw)
    chosen = choose(models, agent, model)
    if agent != "claude":
        return BUILD[agent](gw, models, chosen)
    tiers = config["providers"][name].get("tiers", {}) | profile.get("tiers", {})
    cmd, env = claude(gw, models, chosen, tiers)
    classifier = profile.get("classifier") or config["providers"][name].get("classifier")
    if classifier:
        # A gateway does not run the server-side review, so Claude Code must send its own
        # classifier requests, which CLAUDE_CODE_AUTO_MODE_MODEL then routes to the gateway.
        env["CLAUDE_CODE_AUTO_MODE_MODEL"] = classifier
        env["CLAUDE_CODE_AUTO_MODE_SERVER"] = "0"
    return cmd, env


def with_claude_settings(cmd, env, outside_guest):
    """Layer agentenv's baseline and this launch's routing over the user's Claude settings.

    The baseline is skipped in a guest, which agentenv already configured. A missing kit warns
    instead of failing the launch.
    """
    layers = []
    if outside_guest:
        try:
            layers.append(claude_baseline(runtime.kit_dir()))
        except (LaunchError, OSError, ValueError) as exc:
            print(f"agentlaunch: launching without agentenv's Claude baseline: {exc}", file=sys.stderr)
    layers.append(routing_settings(env))
    return apply_settings(cmd, combine(*layers))


def list_models(config, name):
    profile = config["profiles"].get(name or config["default_profile"], {})
    provider = provider_name(config, name)
    if provider == "native":
        raise LaunchError("use the native harness model picker")
    saved = profile.get("models") or config["providers"][provider].get("models")
    print("\n".join(saved or discover(resolve(provider, config))))
    return 0


def launch_shell(args, extra, config):
    if args.runtime == "host":
        raise LaunchError("launch shell requires sbx or Docker")
    if args.mount and args.runtime != "sbx":
        raise LaunchError("--mount applies only to sbx launches")
    if any((args.agent, args.profile, args.model, args.check_permissions, args.skip_permissions)):
        raise LaunchError("launch shell accepts runtime options and Bash arguments after --")
    command = ["bash", *extra]
    data = guest.snapshot(config, sbx=args.runtime == "sbx")
    if args.runtime == "docker":
        return runtime.docker(command, {}, data)
    net = runtime.workspace_network(config)
    return runtime.sbx(command, data, net, mounts=args.mount, name=args.sandbox_name)


def sbx_profile(args, config, agent, selected, name):
    """Return the profile and provider to use in an sbx guest, which never receives real keys."""
    spec = config["providers"].get(name, {})
    if name == "native" or spec.get("sbx_placeholder") or spec.get("auth") == "oauth":
        return selected, name
    if args.profile or config["defaults"].get(agent):
        raise LaunchError(
            f"{name} has no sbx credential. Run sbx secret set-custom --host <endpoint host> "
            f"--env {spec.get('key_env', 'API_KEY')} --value <key>, then "
            f"agentlaunch provider {name} --sbx-placeholder <PLACEHOLDER>"
        )
    print(f"agentlaunch: {name} has no sbx credential; using native login", file=sys.stderr)
    return "native", "native"


def resolve_guest_launch(args, config):
    """Pick the runtime and, inside a sandbox, fill options from the saved launch."""
    guest_state = config.get("guest")
    if guest_state is None:
        args.runtime = args.runtime or "sbx"
        return
    if args.runtime not in (None, "host"):
        raise LaunchError("nested sandboxes are unsupported; launch from the host instead")
    args.runtime = "host"
    saved = guest_state.get("launch", {}).get(args.target or args.agent or config["default_agent"])
    if not saved:
        return
    args.profile = args.profile or saved["profile"]
    args.model = args.model or saved["model"]
    if saved["skip_permissions"] and not args.check_permissions:
        args.skip_permissions = True


def execute(args, extra, config, *, artifact=None):
    if args.mount and args.runtime != "sbx":
        raise LaunchError("--mount applies only to sbx launches")
    agent = args.target or args.agent or config["default_agent"]
    selected = args.profile or config["defaults"].get(agent, config["default_profile"])
    name = provider_name(config, selected)
    if "guest" not in config:
        # Catalogs are cached; refresh so the model picker lists what the provider serves now.
        # A sandbox registers every provider with opencode, so it refreshes all of them.
        refresh_catalogs(config["providers"] if args.runtime in {"sbx", "docker"} else [name])
        config["providers"] = load()["providers"]
    if args.runtime == "sbx":
        selected, name = sbx_profile(args, config, agent, selected, name)
    if args.runtime in {"sbx", "docker"}:
        data = guest.snapshot(config, sbx=args.runtime == "sbx")
        skip = args.skip_permissions or (args.runtime == "sbx" and not args.check_permissions)
        command = ["agentlaunch", "launch", agent, "--host", "--profile", selected]
        data["guest_launch"] = {
            "agent": agent,
            "profile": selected,
            "model": args.model,
            "skip_permissions": skip,
        }
        if args.model:
            command += ["--model", args.model]
        if skip:
            command.append("--yolo")
        if args.runtime == "sbx":
            net = runtime.workspace_network(config)
            return runtime.sbx(
                [*command, "--", *extra],
                data,
                net,
                keep_shell=True,
                mounts=args.mount,
                name=args.sandbox_name,
                workload=artifact,
            )
        command += ["--", *extra]
        env = {}
        if name == "native":
            command, env = native(agent, "docker", args.model)
            command.extend(extra)
        return runtime.docker(command, env, data, keep_shell=True, image=artifact)
    explicit = bool(args.profile or config["defaults"].get(agent))
    cmd, env = local_command(config, selected, agent, args.model, explicit)
    if agent == "claude":
        cmd = with_claude_settings(cmd, env, outside_guest="guest" not in config)
    auto = "CLAUDE_CODE_AUTO_MODE_MODEL" in env
    cmd.extend(unattended_args(agent, extra, auto) if args.skip_permissions else extra)
    if agent == "opencode" and "OTUI_USE_ALTERNATE_SCREEN" not in os.environ:
        # Render on the main screen so the buffer stays in scrollback after exit, as in agentenv.
        env["OTUI_USE_ALTERNATE_SCREEN"] = "false"
    runtime.host(cmd, env)


def launch_variant(args, config):
    """Build the explicit CLI selection after validating its runtime and harness."""
    if "guest" in config or args.runtime == "host" or args.target == "shell":
        raise LaunchError("launch a variant from the host with a harness and --sbx or --docker")
    agent = args.target or args.agent or config["default_agent"]
    draft = variant_picker.draft_for(args)
    return variants.build(variants.resolve(agent, args.runtime, draft), draft)


def run_picker(args, config, extra):
    prepared = variant_picker.pick(args, config)
    if prepared is None:
        return 0
    launch = parser().parse_args(["launch", prepared.harness, "--runtime", prepared.runtime])
    launch.profile = prepared.profile
    launch.model = prepared.model
    return execute(launch, extra, config, artifact=prepared.artifact)


def main():
    argv = sys.argv[1:]
    cut = argv.index("--") if "--" in argv else len(argv)
    options = argv[:cut]
    if (
        not options
        or options[0] in LAUNCH_TARGETS
        or (options[0].startswith("-") and options[0] not in {"-h", "--help"})
    ):
        options = ["launch", *options]
    args = parser().parse_args(options)
    if getattr(args, "sandbox_name", None) in LAUNCH_TARGETS and not args.target:
        args.target, args.sandbox_name = args.sandbox_name, None  # `--sbx claude` is not a name
    try:
        if args.command in EDIT:
            return update(args)
        config = load()
        extra = argv[cut + 1 :]
        if args.command == "tui":
            return run_picker(args, config, extra)
        if args.command == "preview":
            if cut < len(argv):
                raise LaunchError("environment previews do not take harness arguments")
            plan = variants.resolve(args.target or config["default_agent"], args.runtime,
                                    variant_picker.draft_for(args))
            print(*variants.describe(plan), sep="\n")
            return 0
        if args.command == "launch":
            resolve_guest_launch(args, config)
        if args.command == "launch" and args.internet:
            if args.runtime != "sbx":
                raise LaunchError("--internet applies only to sbx launches")
            ws = runtime.sbx_path(Path.cwd())
            net = runtime.workspace_network(config, ws)
            config["workspaces"][ws] = {**net, "network": "internet"}
        if args.command in {"providers", "profiles"}:
            return show(config, args.command)
        if args.command == "models":
            return list_models(config, args.name or args.profile)
        artifact = launch_variant(args, config) if args.variant or args.layer else None
        if args.target == "shell":
            return launch_shell(args, extra, config)
        return execute(args, extra, config, artifact=artifact)
    except subprocess.CalledProcessError as exc:
        print(f"agentlaunch: {exc.cmd[0]} {exc.cmd[1]} exited {exc.returncode}", file=sys.stderr)
        return exc.returncode
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(f"agentlaunch: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
