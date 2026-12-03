---
name: agentlaunch-default-model-config
description: Use when setting or debugging agentlaunch's default model or Claude haiku, sonnet, or opus tier models in config.json.
category: general
---

# agentlaunch default model resolution

Pin the model explicitly in config. Do not rely on the `choose()` name heuristic, and do not change the heuristic unless the user asks.

Resolution order at launch (`launchlib/cli.py`, `local_command`):

1. `--model` flag
2. the profile's `model` field
3. `config["model_preferences"][agent][profile]`
4. `choose()` in `launchlib/providers.py`: first catalog ID containing `claude-sonnet`, then `sonnet`, then `gpt-`. Codex prefers `gpt-`, `codex`, `sonnet`. No version comparison, so the first-listed match wins.

To set a default:

- Per profile: `agentlaunch profile NAME --provider P --model MODEL`, or set `"model"` on the profile in `~/.config/agentlaunch/config.json`.
- If the profile has a `models` shortlist, `model` must appear in it (`launchlib/configure.py`).
- One model per profile is shared by all harnesses. For different defaults per harness, create one profile per harness and bind each with `agentlaunch set AGENT --profile NAME`.
- Hand-written `model_preferences` entries are populated only by the profile path (`launchlib/state.py`). The sbx path is unverified for hand-written entries.
- `model_preferences` is keyed by profile name. A change under `litellm` does not reach a launch on `litellm1`, which has no `model` and falls back to `choose()`. Check `default_profile` and the profile name the launch actually uses, and set the value on each one.
- Before hand-editing `~/.config/agentlaunch/config.json`, copy it to a backup, then read back the keys you changed. Tell the user which profile names the change covers.

Claude tier aliases (haiku, sonnet, opus) resolve separately from the launch model:

- A `tiers` map on a provider applies when the launch uses the provider name as the profile (`--profile PROVIDER`). A named profile's `tiers` overrides it per tier.
- Unset tiers do not use `choose()`. They take the first catalog entry whose name contains the tier word (`launchlib/harness.py:22-23`), with no version comparison. If the catalog lists `claude-4.5-sonnet` before `claude-5.5-sonnet`, `sonnet` resolves to 4.5 even when `model` is 5.5. To make every alias a specific version, set `haiku`, `sonnet` and `opus` explicitly.
- `agentlaunch profile NAME --haiku ID --sonnet ID --opus ID` writes the profile's `tiers`.
- A tier does not choose the startup model. `ANTHROPIC_MODEL` comes from the four steps above, so start on a tier model by setting `model` or passing `--model`.
- Before relaunching, remove stale `ANTHROPIC_DEFAULT_*` entries and any `model` key from the guest's `settings.json`. Claude writes them after `/model`, and they compete with profile values.
- When a configured value seems ignored, first check which level reads it (provider or profile name) and read the launch log, then change code only if the config is read correctly.

Before proposing a code change, state which of the four steps selected the model.
