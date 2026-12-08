# Roadmap

## Open bug: config changes fork the sbx VM and strand its session context

**Observed (2026-12-06):** `sbx ls` showed two running sandboxes for the agentenv workspace,
`sbx-variants-f71148` (21h old, manually started, holds agent conversations) and
`sbx-variants-0d894e` (new, newer config, no history).

**Root cause:** `sandbox()` in `launchlib/runtime.py` hashes workspace, kit, network mode,
effective network rules and mounts into the VM name. Changing any of them (a provider URL, an
`--allow` rule, `network internet`) selects a new VM. The old VM is left running with its
in-guest state (`~/.claude`, `~/.codex`, opencode data). Only the bind-mounted workspace is shared.

**Done:** a launch-time warning (`warn_other_sandboxes`). Creating a new sandbox lists other
sandboxes of the same workspace that hold saved Claude, Codex or opencode conversations, with a
count and latest date per harness. Silent when none exist. It does not stop the fork.

**Possible approaches for the fork itself:**

1. Drop mutable settings from the hash. Network mode and rules can be re-applied to an existing
   VM (`allow_network`), so only kit and mounts, which are fixed at `sbx create`, should select a
   VM. Removes most forks. Open question: is the kit path the only thing that must force a new VM?
   Needs a migration for existing hashes (reopen old names, as `legacy_name` does) and a way to
   re-apply rules when they change, since `_apply_sandbox_policy` runs once (`ready` flag).
2. Persist agent state outside the VM: mount a per-workspace host directory for `~/.claude`,
   `~/.codex` and the opencode data dir via `--mount`, so context survives any new VM. Costs
   isolation (the guest writes host-side agent state), so make it opt-in. sbx v0.54.1 has
   `create --volume`, but it is cloud-only; local sandboxes have no VM-to-VM volume.
3. Offer to migrate: copy conversation dirs from the old VM into the new one at creation (`sbx
   exec` tar pipe), or prompt to reopen the old sandbox instead.

**Next steps:** decide between 1 and 2 (they combine); then implement 1 first, with tests for
policy re-application on reopen.

## Variants support

**Parallel launcher and agentenv development.** The agentenv handoff is available at
`variants` commit `c184b55`. The [launcher design and JSON examples][variants-design] cover
discovery, a successful blend, and a settings conflict.

[variants-design]: docs/superpowers/specs/2026-12-06-variants-support-design.md

- [x] Implement read-only TUI and CLI selection previews against the shared fixture messages.
- [ ] Confirm the JSON command transport and messages against agentenv's live catalog and resolver.
- [ ] Connect the real resolver. Save a TUI blend and reopen it through the CLI.
- [ ] Verify sbx reuse and named VM compatibility, Docker artifact selection, and native install
      record inspection. Document the commands as each runtime becomes available.

## Small fixes

- **rdsec OpenRouter filter skipped on an empty cache.** `list_models` and the host launch
  fallback in `launchlib/cli.py` call `discover()` directly, so `rdsec`/`rdsec-ccug` show
  OpenRouter-routed models until a catalog is saved. Apply `filter_openrouter_models` there, or
  inside `discover`.

## Unverified assumptions

- Whether an sbx secret placeholder survives a provider key update (provider-setup skill).
- Whether hand-written `model_preferences` entries apply on the sbx path; only the profile path
  (`launchlib/state.py`) is known to populate them.

## Not planned

- Windows/PowerShell launch and legacy agent-shell store migration (out of the MVP; see README).
- VPS runtime: not an agentlaunch runtime today; deferred unless requested.
