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
   isolation (the guest writes host-side agent state), so make it opt-in. sbx has no VM-to-VM
   volume that I know of.
3. Offer to migrate: copy conversation dirs from the old VM into the new one at creation (`sbx
   exec` tar pipe), or prompt to reopen the old sandbox instead.

**Next steps:** decide between 1 and 2 (they combine); then implement 1 first, with tests for
policy re-application on reopen.

## Known failing tests (fail on a clean checkout, unrelated to the above)

- `test_network_mode_is_saved_per_workspace`: `KeyError` on the saved workspace path.
- `test_network_update_and_invalid_model`: same `KeyError`.
- `test_sandbox_reopens_existing_hash_only_name`: stub `sbx` sees `create`, so the legacy
  hash-only name is not reopened.

Not yet root-caused. The first two may be a workspace key mismatch (`/tmp/...` vs `sbx_path`);
the third may be the identity hash drifting from the test's expected name.

## Variants support (branch `variants-support`)

Design: [docs/superpowers/specs/2026-12-06-variants-support-design.md](docs/superpowers/specs/2026-12-06-variants-support-design.md)

- [ ] Verify `sbx create --help`: how mixins and kit sets are passed (today one kit positional).
- [ ] agentenv side (external): `variant resolve --json`, deterministic image tag per hash,
      readable per-harness installed-selection record.
- [ ] `launchlib/variants.py`: collect `--variant` / `--layer`, call resolver, print plan, confirm
      (`--yes` to skip). Tested against a fake resolver.
- [ ] Docker: image tag from resolved hash; build via `agentenv build --from … --layer …` if missing.
- [ ] sbx: add variant hash to sandbox identity (`runtime.py` identity parts); pass kit/mixins at
      create; keep old sandbox and print a notice on change.
- [ ] Host: compare selection with the agentenv install record; stop with the install command on
      mismatch. Stop reading static `kit/claude/settings.json` for the Claude baseline
      (`harness.py`); use the resolver's rendered config.
- [ ] Saved variant names (see open decisions).
- [ ] README, CHANGELOG.

### Open decisions
- Where saved variants live: agentenv (recommended) or agentlaunch `config.json`.
- VPS runtime: not an agentlaunch runtime today; deferred unless requested.
- Whether existing agentenv installs migrate to `development` (agentenv owner decision).
