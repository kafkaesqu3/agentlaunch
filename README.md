# agentlaunch

A profile selects an endpoint, credential and model catalog. Choose the harness and runtime each time you launch. The default runtime is sbx. Use `--host` to run on the current machine, including from inside an existing container or VM.

```sh
agentlaunch launch claude --host --profile litellm  # on this machine
agentlaunch claude --sbx --profile litellm         # in a persistent workspace microVM
agentlaunch launch shell                          # Bash in the workspace microVM
agentlaunch launch shell --docker                 # Bash in a disposable container
agentlaunch opencode --docker --profile litellm    # in a disposable container
agentlaunch set codex --profile litellm            # save a local default for Codex
agentlaunch codex                                 # use that default
agentlaunch update --profile litellm               # refresh the shared model catalog
```

Bare `agentlaunch` launches the configured default harness (initially Claude). Selection order is the explicit `--profile`, the harness default saved by `set`, then the common fallback saved by `use`. `agentlaunch profiles` displays those choices. Everything after `--` is passed to the harness.

Provision the host harnesses, container image or sandbox kit with [agentenv](../agentenv/README.md). The launcher uses Python 3.9+ on macOS or Linux. To install it from a checkout with `~/.local/bin` on PATH:

```sh
mkdir -p ~/.local/bin
ln -s "$PWD/agentlaunch" ~/.local/bin/agentlaunch
```

## Command guide

Start with `agentlaunch profiles` if you want to see what you can launch with, or run `agentlaunch COMMAND --help` for a command's options.

| Command | When to use it |
| --- | --- |
| `agentlaunch` | Start your configured default harness (Claude on a fresh setup) in the workspace's sbx microVM. |
| `agentlaunch launch claude\|codex\|opencode` | Choose which harness to start. For example, `agentlaunch codex` is shorthand for `agentlaunch launch codex`. Add `--host` to run on the current machine, `--docker` for a fresh container, or `--sbx` for the default persistent microVM (`--sbx NAME` creates or reopens a sandbox by that name). Use `--profile NAME` and `--model ID` to override those choices for this launch. |
| `agentlaunch launch shell` | Open Bash in the workspace's sbx microVM. `agentlaunch shell` does the same thing. Add `--docker` for Bash in a fresh container. |
| `agentlaunch providers` | See the configured endpoints and where their credentials come from. |
| `agentlaunch provider NAME` | Add or edit a shared API endpoint. A new provider needs `--url URL` and either `--key-env VARIABLE` or `--key-stdin`. You can launch with the provider's name directly as a profile. |
| `agentlaunch profiles` | See the names you can pass to `--profile`, each one's provider, model count, default model, Claude tier pins and classifier, and the saved defaults. |
| `agentlaunch profile NAME --provider PROVIDER` | Give an existing provider another launch preset. Use `--models ID ...` for a shortlist or `--model ID` to pick the starting model for that profile. For Claude, `--haiku ID`, `--sonnet ID` and `--opus ID` set what each tier alias resolves to; unset tiers fall back to a name match. |
| `agentlaunch models [NAME]` | See the models available through a profile or provider. Omit the name to use the common fallback profile. A profile shortlist limits what appears. |
| `agentlaunch update [NAME]` or `agentlaunch sync [NAME]` | Fetch and save the provider's latest model catalog. Pass a profile name to refresh its underlying provider, or omit the name to refresh the provider behind the common fallback profile. Existing profile shortlists are preserved. |
| `agentlaunch use PROFILE` | Save the common fallback for future launches. For example, `agentlaunch use litellm` makes LiteLLM the fallback for harnesses without their own saved profile. |
| `agentlaunch set AGENT --profile PROFILE` | Save a profile for one harness. For example, `agentlaunch set codex --profile litellm` makes future Codex launches use LiteLLM unless you pass a different `--profile`. |
| `agentlaunch network restricted\|internet` | Save the network policy for the current workspace's future sbx launches. Other workspaces keep their own policy (default: restricted). Restricted mode allows the default destinations and configured endpoint hosts. Add extra hosts with repeatable `--allow HOST[:PORT]` options. Internet mode requests broad TCP access. |
| `agentlaunch network allow --allow HOST[:PORT] [--sandbox NAME]` | Add a network allow rule to an existing sbx sandbox. Repeat `--allow` to add multiple rules. |

## Select and launch an agentenv environment

Put the variant-capable agentenv checkout's `tools/` directory first on the launcher host's PATH.
Run agentlaunch from the project you want mounted. The TUI starts on base. Toggle numbered
variants and layers together, or open it with a selection. Each edit previews its origins,
settings, capabilities and artifact availability. Enter `launch` to build and start it.

```sh
export PATH="/path/to/agentenv/tools:$PATH"
agentlaunch tui codex --runtime sbx --variant development --layer scraping
```

Use `target HARNESS RUNTIME`, `profile NAME` and `model ID` in the picker to change the launch.
Entering `profile` or `model` alone restores its default. `refresh` reloads the catalog and
`q` exits. Listed MCP groups are available for enrollment. The selection itself installs the
layer software and skills. Host selections support preview only.

The equivalent scriptable commands use the same resolver and repeated selectors:

```sh
agentlaunch preview codex --runtime sbx --variant development --layer scraping
agentlaunch launch codex --sbx --variant development --layer scraping
agentlaunch launch codex --docker --variant development --layer scraping
```

An explicit variant launch checks the build result. Docker runs the returned immutable image ID.
sbx uses the prepared directory as the primary workload kit. Its path selects the automatic VM
for the workspace. With an explicit kit, a custom VM name can reopen a VM recorded with that kit.
Use a fresh name for a different or unknown kit. Use `--variant base` for an explicit base build.

**sbx v0.54.1 compatibility.** On the tested host, agentenv `bbf6e24` returns a directory ending
in a build hash. sbx builds the image, then rejects that hash as an unknown agent. A kit reference
ending in `shell` passed the live check. See the [host acceptance result][variant-check].
Inside a started guest, run `agentenv variant installed --verify --json` to inspect the installed
features and compare its `environmentId` with the preview.

[variant-check]: docs/superpowers/specs/2026-12-06-variants-support-design.md#host-acceptance

## Configure an endpoint and its profiles

The private config is `~/.config/agentlaunch/config.json` or `$XDG_CONFIG_HOME/agentlaunch/config.json`, mode 0600. Each provider name is itself a usable profile. Optional named profiles can share its endpoint and narrow its model list.

```sh
agentlaunch profile litellm1 --provider litellm --models claude-sonnet
agentlaunch claude --sbx --profile litellm1
agentlaunch opencode --profile litellm1
```

A separate endpoint or key gets its own provider entry. For example, to create an enterprise endpoint from an existing shell secret and select it for Claude:

```sh
printf '%s' "$ENTERPRISE_TOKEN" | agentlaunch provider enterprise \
  --url https://gateway.example.org/anthropic --protocol anthropic --key-stdin
agentlaunch update --profile enterprise
agentlaunch set claude --profile enterprise
```

A complete illustrative configuration:

```json
{
  "version": 2,
  "default_agent": "claude",
  "default_profile": "enterprise",
  "defaults": {"opencode": "small"},
  "network": "restricted",
  "allow": [],
  "providers": {
    "enterprise": {
      "url": "https://gateway.example.org/anthropic",
      "protocol": "anthropic",
      "auth": "bearer",
      "api_key": "<enterprise access key>",
      "models": ["company-sonnet", "company-haiku"]
    }
  },
  "profiles": {
    "small": {"provider": "enterprise", "models": ["company-haiku"]}
  }
}
```

- `agentlaunch provider NAME` updates the endpoint in place for every profile that refers to it. `--key-stdin` stores a literal key. `--key-env VARIABLE` switches to an environment reference. `--env-file PATH` supplies an optional fallback for that variable from a plain `KEY=VALUE` file. An endpoint URL is the API base, including any deployment path prefix. A trailing `/v1` is accepted.
- `agentlaunch sync [PROFILE_OR_PROVIDER]` authenticates to `/v1/models`, deduplicates concrete IDs and atomically saves the inventory. A failed refresh preserves the previous catalog. Before the first sync, a launch discovers models on demand. A saved catalog lets the next launch start without a discovery request.
- `agentlaunch profile NAME --models model-a model-b` sets the picker shortlist for just that profile. An empty `--models` restores the full provider catalog. `agentlaunch provider NAME --models model-a model-b` supplies a manual catalog for gateways without discovery. Sync replaces the provider catalog and preserves each profile’s shortlist.
- `--model ID` selects the starting model. Without a pin the launcher prefers a GPT model for Codex and a Sonnet model for Claude or OpenCode when available. Some inventories include embedding or image models. Use a profile shortlist to select models suitable for coding.
- `agentlaunch set claude --profile enterprise` changes future Claude launches on this machine. Existing sessions keep their current settings. Directly running the raw harness binary uses its own configuration.

## Another shell in the guest

Both guest runtimes install the same `agentlaunch` command under the agent user's `~/.local/bin` at startup. Each guest receives a private copy of **all configured profiles and their available credentials**. Code running as the guest user can read those keys. Host key-file references are resolved before transfer.

Run `agentlaunch launch shell` from the workspace to open Bash. It creates or reopens the same sbx VM used by harness launches with the current network policy and syncs the host profiles. `agentlaunch shell` is shorthand. Pass Bash arguments after `--`, for example `agentlaunch launch shell -- -c 'pwd'`.

Run `agentlaunch launch shell --docker` to start Bash in a fresh Docker container with the current directory mounted at `/workspace`. The container is removed when Bash exits. To join an already running container, use `docker exec -it CONTAINER bash`. From either guest shell:

```sh
agentlaunch update --profile litellm
agentlaunch set claude --profile native
agentlaunch launch claude                  # use the harness defaults
agentlaunch claude --profile litellm       # LiteLLM for just this process
```

A guest gets its initial defaults from the host. Later guest defaults and catalog refreshes are local to that guest. On sbx re-entry, changed host provider entries are imported. Guest catalog edits survive when the corresponding host entry is unchanged. A restricted VM can use the configured endpoint hosts and the extra hosts in its creation policy. To grant a new host, update the host allowlist and launch with the updated policy.

Legacy configurations are converted when read and saved on the next configuration edit. Standard names such as `claude-litellm` and `codex-litellm` become the shared `litellm` profile. Harness-specific model preferences and custom shortlists are retained. Existing per-provider VMs remain accessible by their sbx names.

## Providers and harness protocols

| Built-in provider | Endpoint | Credential source on a fresh installation |
| --- | --- | --- |
| `litellm` | `LITELLM_BASE_URL` or `http://localhost:4000` | `LITELLM_MASTER_KEY` |
| `anthropic_url` | `ANTHROPIC_BASE_URL`, `ANTHROPIC_URL` or the official Anthropic API | `ANTHROPIC_AUTH_TOKEN` or `ANTHROPIC_API_KEY` |
| `native` | Harness defaults | Existing host login, agentenv sbx credential binding, or exported native API credentials in Docker |

An explicit `provider NAME --url URL` takes precedence over the preset endpoint variable. Create additional named providers for additional keys, even when they share a URL. Use `--auth api-key` for an Anthropic `x-api-key` credential, or `--auth bearer` for a bearer token.

Use `--auth oauth` for Claude's own account login, which needs no key:

```sh
agentlaunch provider anthropic_url --auth oauth
agentlaunch claude --host --profile anthropic_url
```

An OAuth provider launches only Claude. The launch passes `--settings` env that sets `ANTHROPIC_BASE_URL` to the provider URL and blanks `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_API_KEY`, the cloud-provider switches, `ANTHROPIC_MODEL` and the three `ANTHROPIC_DEFAULT_*_MODEL` pins. That beats gateway values pinned in `~/.claude/settings.json`. `CLAUDE_CODE_OAUTH_TOKEN` is left alone, since it is the login. Nothing is secret, so the JSON stays inline. Switching a provider to OAuth deletes its stored key and `url_env`, so an exported `ANTHROPIC_BASE_URL` cannot redirect the login. The provider has no catalog, tiers or classifier, and Claude's own model picker applies. `--model ID` still passes through. It needs no sbx placeholder, and `native` is unchanged.

For host launches, configure the provider's real key with `--key-env` or `--key-stdin`. For `--sbx`, register the key with `sbx secret set-custom` for the endpoint and sandbox, then save the generated placeholder with `agentlaunch provider NAME --sbx-placeholder PLACEHOLDER`. Agentlaunch sends only the placeholder to sbx guests. The disposable `--docker` runtime still uses the regular provider credential.

| Harness | What the remote endpoint must serve | What the launcher supplies |
| --- | --- | --- |
| Claude Code | Anthropic Messages | Base URL, auth, selected model, family defaults and `modelPicker` settings |
| Codex | OpenAI Responses | Named provider, key variable, selected model and a local Codex-format catalog |
| OpenCode v2 | OpenAI-compatible Chat Completions, or Anthropic Messages with `--protocol anthropic` | Per-launch provider and model inventory in a private server process |

A Messages-only enterprise endpoint can serve Claude and OpenCode directly. For Codex, select a gateway such as LiteLLM exposing that deployment through `/v1/responses`. A provider may advertise a model while lacking the protocol or tool-calling capability a harness needs. [Claude model configuration](https://code.claude.com/docs/en/model-config) · [Codex configuration](https://developers.openai.com/codex/config-reference/) · [OpenCode providers](https://opencode.ai/docs/providers/)

## Runtimes and network access

| Runtime | Workspace and lifecycle |
| --- | --- |
| `host` | Executes the installed CLI in the current directory with its existing user configuration. Claude also receives the sibling agentenv kit's `claude/settings.json` (without plugin keys) and statusline through `--settings`, which outranks `~/.claude/settings.json`, so host and sandbox match without modifying your files. The statusline runs on `node` from `PATH`. A missing kit or `node` prints a warning and launches without the baseline. Guests skip it, since agentenv already configured them. Claude applies an `env` block in `settings.json` over the launcher's environment, so a profile that is not `native` also passes its endpoint, credential and models through `--settings`, which beats any value pinned there, and blanks the other credential variables. That file holds the credential, so it is written with mode `0600` as `claude-<pid>.json` beside `config.json`, and files left by exited launches are removed on the next launch. |
| `docker` | Runs `agentenv-base` with the current directory at `/workspace`. Each invocation gets a fresh container. Workspace edits persist. Container-local sessions end with removal. Override the image with `AGENTLAUNCH_IMAGE`. Bind-mount write access depends on the image user’s access to the host directory. |
| `sbx` | Creates or reopens a persistent microVM from the sibling `agentenv` kit. Override with `AGENTLAUNCH_KIT` (absolute kit directory or OCI kit reference). Each launch runs the agentenv entrypoint in the mounted workspace. |

New sbx sandboxes use names like `sbx-my-project-<hash>` in `sbx ls`.
The project name comes from the current directory. Existing sandboxes reopen under their original
names.

### Git worktrees in sbx

A linked Git worktree, such as one created by Orca or `git worktree add`, keeps its repository in
the main checkout's `.git` folder. A bind mount of the worktree alone cannot reach that folder, so
sbx launches from a linked worktree use `sbx create --clone` instead. The agent works on a private
clone of the main checkout, and sbx mounts your repository read-only.

- At launch, the clone fetches from your repository through a `host` remote and checks out the
  worktree's branch, tracking `host/<branch>`. Unpushed branches work. The clone's `origin` keeps
  your repository's upstream URL. Uncommitted changes and ignored files in the worktree are not
  copied into the sandbox.
- When the agent exits, agentlaunch fetches the agent's commits from the `sandbox-<name>` remote
  and fast-forwards the worktree. If the branches have diverged, it leaves the worktree unchanged
  and the agent's commits stay in `sandbox-<name>/<branch>`.
- The agent's edits reach the worktree only after it commits them and exits.
- The clone commits with your host `user.name` and `user.email`, so commits don't carry the
  sandbox's user and hostname. The launch stops if either is unset.
- The worktree must have a branch checked out. A detached HEAD is rejected.

Other workspaces, including normal checkouts, are bind-mounted as before. Sandboxes created for a
worktree before this change are not reused. Remove them with `sbx rm`.

Sbx launches bypass tool permission prompts in Claude and Codex. OpenCode's default UI and `run` command auto-approve requests and honor explicit denials. Pass `--check-permissions` to use the harness's normal permission behavior for one sandbox launch. Pass `--yolo` (alias `--skip-permissions`) to skip permission prompts on any runtime: `--dangerously-skip-permissions` for Claude, `--dangerously-bypass-approvals-and-sandbox` for Codex, `--auto` for OpenCode. Claude uses auto mode instead when the profile has a classifier model. The microVM still enforces its own isolation and network policy.

```sh
agentlaunch network restricted --allow github.com:443 --allow registry.npmjs.org:443
agentlaunch network internet
agentlaunch network restricted
```

After a harness exits in sbx or Docker, you land in Bash inside the guest (Ctrl+D leaves). Run `agentlaunch launch claude` there to relaunch with the same profile, model, and permission mode; the guest never starts nested sandboxes.

Pass `--mount PATH[:GUEST_PATH][:ro]` (repeatable) to `agentlaunch launch` or `agentlaunch shell` to mount extra host folders in the sbx VM, for example `--mount ~/docs:ro --mount ~/data:/workspace/data`. sbx fixes mounts when it creates the VM, so a different mount set selects a different VM; the flag has no effect on a VM that already exists with that set.

Pass `--internet` to `agentlaunch launch` (or `agentlaunch shell`) to use internet mode for that one sbx launch without changing the saved policy.

These commands save the policy for the current workspace only, for subsequent sbx launches there. Restricted mode combines the default TCP allowlist, each configured endpoint’s host and port, and the workspace’s explicit allowlist. The kit, existing sbx global rules and organization policy still apply. Internet mode requests the sbx wildcard TCP allow rule. Launching with a different workspace, kit, access mode or set of effective network rules selects a distinct VM. Switching back reopens the previous VM and its history. `sbx ls` lists them. Inspect effective rules with `sbx policy ls SANDBOX`. Docker uses ordinary Docker networking. Loopback provider URLs are translated to `host.docker.internal` in both guest runtimes. On Linux Docker the proxy must listen on an address reachable from the bridge.

The restricted-mode TCP defaults are `mcp.exa.ai:443`, `releases.astral.sh:443`,
`mother.taild22c7.ts.net:4000`, `100.111.157.51`, `100.85.107.118`, and
`100.85.107.118:8080`. Agentlaunch applies the rules silently at startup and
reports policy errors.

From a workspace with exactly one running sandbox, add a rule in place with
`agentlaunch network allow --allow github.com:443`. If several running sandboxes
mount the directory, use `--sandbox` with a name from `sbx ls`.

```sh
agentlaunch network allow --sandbox "$sandbox_name" --allow github.com:443
```

All profiles in a VM share its network policy. For native sbx authentication, provision and approve the host service/domain bindings described in agentenv before unattended creation. Claude may show its theme and workspace trust prompts on first interactive use. [Agentenv credential setup](../agentenv/README.md)

## Review of the agent-shell handoff

The comparison identified a real failure mode when empty host stores hide agentenv’s baked environment scripts. This launcher mounts the project and starts the image through its own entrypoint. It leaves the installed harness configuration in place. The current agent-shell working tree already has an agentenv-kit path alongside its legacy sandbox bootstrap. Agentlaunch uses that kit contract directly. [Feature comparison](../agent-shell/docs/agentenv-feature-comparison.md) · [Existing sandbox launcher](../agent-shell/lib/sandbox.sh) · [Agentenv entrypoint](../agentenv/docker/entrypoint.sh)

The old model helpers established support for deployment-specific endpoint paths, authenticated catalog discovery and the Claude picker format. They rewrite persistent harness settings or regenerate a particular proxy deployment. Agentlaunch keeps the provider catalog in its own private config and applies the selected profile at launch. Image builds, agent installation and kit credential hooks stay in agentenv. The MVP covers POSIX host launch, ephemeral Docker and persistent local sbx. Windows/PowerShell launch and legacy store migration are outside this release; image variants are planned in [ROADMAP.md](ROADMAP.md). [Claude model helper](../agent-shell/providers/claude_models.py) · [Provider sync](../agent-shell/providers/sync_models.py) · [Kit descriptor](../agentenv/spec.yaml)

Run the launcher regression tests with `python3 -m unittest discover -s tests -v`.
