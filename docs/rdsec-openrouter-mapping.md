# rdsec OpenRouter filtering

As of this implementation, agentlaunch excludes OpenRouter-routed models from `rdsec` and
`rdsec-ccug` provider catalogs. These models are removed during sync and from agent configurations
(Claude model picker, Codex catalog, OpenCode model list).

## Filtered models

Based on the authoritative console list (25 models), 20 were removed from `rdsec` and 1 from
`rdsec-ccug`:

**Models ending in `-openrouter`** (8 total):
- `voxtral-small-transcribe-3-0-openrouter`
- `voxtral-mini-transcribe-3-0-openrouter`
- `deepseek-v4.1-flash-1017-openrouter`
- `deepseek-v4.1-flash-openrouter`
- `deepseek-v4-pro-0813-openrouter`
- `deepseek-v4-flash-0731-openrouter`
- `glm-5.2-openrouter`
- `kimi-k3.1-pro-openrouter`

**Bare models confirmed as OpenRouter-routed** (12 total):
- `minimax-m3`
- `qwen3.8-27b`
- `nemotron-3-ultra-550b`
- `step-3.7-flash`
- `ring-2.6-1t`
- `mistral-medium-3.5`
- `rone-auto`
- `jev-1.13`
- `muse-spark-open`
- `mistral-large-4`
- `nemotron-3.5-super-vl`
- `step-5-preview`

## Implementation

The filter is implemented in `launchlib/providers.py:filter_openrouter_models()` and applied during
`agentlaunch update`/`sync` and the catalog refresh before each launch, for `rdsec` and
`rdsec-ccug` providers only. `agentlaunch models` and host launches with no saved catalog skip it
(tracked in `ROADMAP.md`). The `litellm` provider is
unchanged — it serves `rdsec/` prefixed IDs and OpenRouter routing is handled by its own
configuration.

New syncs automatically exclude these models. Existing saved catalogs were cleaned manually.
