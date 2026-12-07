# agentlaunch support for agentenv variants (draft)

Status: draft from a design discussion; not approved. Source spec: agentenv "Composable
agentenv layers" (2026-12-06), whose handoff doc was not available when this was written.

## Request
Select a named agentenv variant with flags, combine variants or layers for one launch, and save
a combination under a name (e.g. `development` + `web-research` -> `research-dev`), usable with
Claude, Codex or OpenCode on host, Docker, or sbx. The provider profile stays independently
selectable. agentenv resolves dependencies once and explains conflicts.

## Shared flow
1. Collect `--variant`, `--layer` (repeatable; flag names are proposals) or a saved name.
2. Run `agentenv variant resolve … --json`: ordered layers, hash, conflicts, artifacts needed.
3. Print the plan; require confirmation before any build or install (`--yes` skips).
4. Hand the resolved hash to the runtime step. Profile and `packet(config)` bootstrap unchanged.

## Per runtime
| Runtime | Today | Selection becomes | Changed selection |
| --- | --- | --- | --- |
| Docker | `docker run` of `AGENTLAUNCH_IMAGE` or `agentenv-base`; disposable | image tag from hash; build with `agentenv build --from <parent> --layer …` if missing | different hash runs a different image |
| sbx | `sbx create … kit source`, persistent (`runtime.py` sandbox()) | kit plus mixins, or a kit set, at create time | add hash to the identity hash so a new sandbox is created; keep the old one, print a notice, never mutate in place |
| Host | `os.execvpe` of installed harness; Claude baseline read from `kit/claude/settings.json` | nothing built; compare with agentenv's per-harness install record | on mismatch stop with `./install.sh --variant X`; run only with consent |

## Issues in current code
- Host baseline (`harness.py` claude_baseline) reads the static base settings; a host launch of a
  variant would silently get base settings. Use the resolver's rendered config.
- sbx accepts one kit positional today; mixins/kit sets need different arguments (unverified).
- Inside an agentenv guest, only report the recorded selection; do not change it.

## Needed from agentenv
`variant resolve --json`; deterministic image tag per hash; readable installed-selection record.
Build agentlaunch against a fake resolver and record reader until they exist.

## Saved variants
Recommendation: store in agentenv (an environment definition, useful without agentlaunch);
agentlaunch only remembers the last selection per harness or workspace, like `set`.
Fallback: a `variants` section in agentlaunch `config.json` holding layer names only.

## Out of scope
VPS runtime (not an agentlaunch runtime today).

## Order of work
1. Resolve and print plan, no side effects. 2. Docker. 3. sbx identity, then mixins.
4. Host match check. 5. Saved names.
