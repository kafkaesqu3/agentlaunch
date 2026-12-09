# Changelog

## Unreleased
- Add `launch --yolo` (alias `--skip-permissions`) to start Claude, Codex or OpenCode without permission prompts on the host or in Docker, as sbx launches already do.
- Warn before an sbx launch when `sbx` is not installed or not on PATH.
- Build and launch agentenv variants from the TUI or with repeatable `launch --variant` and
  `--layer` options. Use the primary workload kit in sbx and the immutable image ID in Docker.
  Named sbx launches with an explicit kit check the VM's recorded kit before reuse.
- Add `tui` and `preview` for read-only environment selection, with recorded agentenv examples
  for trying the picker while the resolver is in development.
- Document the proposed agentenv variants integration with catalog, blend, and conflict examples.
- `profiles` now shows each profile's model count (shortlist or provider catalog), and under it the default model, Claude tier pins and classifier a launch would use, provider values included. Harness defaults are marked on the profile's line instead of being listed at the end. Columns are aligned instead of tab-separated.
- `profile NAME` with a provider name or `native` now explains that the name is a built-in profile and points to `provider NAME` or `use NAME`, instead of the unclear "choose a profile name distinct from provider names".
- Creating a new sbx sandbox now warns when other sandboxes of the same workspace hold saved Claude, Codex or opencode conversations, listing each sandbox with a per-harness count and latest date. A config change selects a fresh VM and leaves the old one's history behind. Stopped sandboxes are started to be inspected, then stopped again. Nothing prints when none are found.
- Every subcommand's `--help` now opens with a description (e.g. `profiles -h`), instead of showing only usage and `-h`.
- Host opencode launches set `OTUI_USE_ALTERNATE_SCREEN=false` (unless already set), so the TUI buffer stays in terminal scrollback after exit, as in agentenv images.
- Fix opencode provider config: use the `provider` key with `npm` and `options`, as opencode reads it. The old `providers`/`package`/`settings` shape was ignored, so opencode reported `Provider not found: agentlaunch` and showed no gateway models.
- Every launch refreshes the provider's cached model catalog first (sbx and Docker launches refresh every provider), so the harness model picker matches what the provider serves now. An unreachable provider keeps its cache with a warning; profiles with an explicit `--models` list stay pinned.
- Fix `launch opencode --host` printing opencode's help: stop passing `--standalone`, which opencode 1.18 rejects.
- Add `opencode.ai:443` and `models.opencode.ai:443` to the default sbx allow rules, so opencode can load its model catalog.
- Every sbx or Docker launch now registers each provider that has a credential and a cached catalog (`agentlaunch sync NAME`) in the guest's opencode config, so opencode lists LiteLLM and the others whichever harness started the guest. The provider's own `agentlaunch` entry still applies to `launch opencode`. Codex and Claude are unchanged.
- `--sbx NAME` creates or reopens the sbx sandbox with that name, whatever its network policy or mounts (applied once, on creation). Bare `--sbx` still derives a name from the workspace.
- Add `provider NAME --auth oauth` for Claude's own account login with no key. Claude launches with `--settings` env that sets `ANTHROPIC_BASE_URL` to the provider URL and blanks the API-key, auth-token and model pins, so a gateway pinned in `~/.claude/settings.json` cannot capture it. An OAuth provider is exempt from the missing-credential failure for explicit profiles, drops its stored key and `url_env`, and needs no sbx placeholder. `native` is unchanged.
- A host launch that names a profile (`--profile`, or a default set with `use`) now fails when its credential is missing, instead of starting the harness's own login, which could send the session to a different endpoint such as one pinned in `~/.claude/settings.json`. An unnamed launch still falls back with a warning.
- Fix Claude launches whose profile was overridden by an `env` block pinned in `~/.claude/settings.json` (a pinned `ANTHROPIC_BASE_URL` sent every profile, including `anthropic_url`, to that endpoint). Profiles other than `native` now pass their endpoint, credential and models through `--settings`, which outranks the user settings, and blank the unused credential variables so a pinned token is not sent to the new endpoint. The credential goes in a `0600` file, not in argv.
- Host Claude launches apply agentenv's baseline settings and statusline through `--settings` so the host matches an agentenv sandbox. The kit comes from `AGENTLAUNCH_KIT` or the sibling `agentenv`, plugin keys are left out, and a missing kit or `node` warns instead of failing the launch.
- Inside an sbx or Docker guest, `agentlaunch launch AGENT` runs with `--host` implied and reuses the profile, model, and permission mode of the launch that created the guest, so you can relaunch a harness from the guest shell with the same models. `--sbx` and `--docker` in a guest are rejected.
- Add repeatable `launch --mount PATH[:GUEST][:ro]` to mount extra host folders in an sbx VM. Mounts are passed to `sbx create`, so each mount set selects its own VM.
- Add default sbx TCP allow rules for Exa MCP, Astral releases, and the configured Tailscale destinations. Suppress normal network policy output during sandbox startup.
- Add `profile --haiku/--sonnet/--opus ID` so a profile pins the models Claude's tier aliases resolve to, instead of relying on name matching or `cc-switch`. A `tiers` map on a provider applies to launches that use the provider name; a profile's tiers override it per tier.
- Open Bash in the sbx or Docker guest after a harness exits, instead of returning straight to the host.
- Fall back to the harness's own login when a provider credential is missing, instead of failing the launch.
- Run sbx launches from a linked Git worktree (Orca, `git worktree add`) on an `sbx create --clone` of the main checkout, so git works inside the sandbox. The worktree's branch is checked out at launch, and the agent's commits are fast-forwarded into the worktree on exit.
- Name sbx sandboxes `sbx-<folder>-<6-char hash>`, using only the workspace folder (not the whole Windows path under WSL).
- Add `launch --internet` to request broad sbx network access for one launch without saving the policy.
- Convert kit and workspace paths with `wslpath -w` when `sbx` is a Windows executable (WSL).
- Report a missing sbx kit with the `AGENTLAUNCH_KIT` hint.
- `--sbx` without a saved sbx credential now falls back to the native login (or explains the fix when a profile is chosen explicitly) instead of failing inside the guest.
