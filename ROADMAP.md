# Roadmap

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
