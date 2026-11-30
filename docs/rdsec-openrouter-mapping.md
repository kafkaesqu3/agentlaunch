# rdsec model mapping: OpenRouter coverage

Source: the saved catalog in the private agentlaunch config (`~/.config/agentlaunch/config.json`),
provider `rdsec` (246 model IDs), cross-checked against the authoritative OpenRouter list the user
pasted from the rdsec console (25 IDs). The stored `rdsec` credential is an sbx proxy placeholder,
so no live endpoint calls were made.

## The 25 OpenRouter-routed models, checked against the catalog

"Suffix" is whether the catalog ID ends in `-openrouter`. Everything below was found in the `rdsec`
catalog except where marked missing.

| Model ID | Suffix | In rdsec catalog | Upstream (from console) |
| --- | --- | --- | --- |
| `voxtral-small-transcribe-3-0-openrouter` | yes | yes | mistralai/voxtral-small-transcribe-3-0 |
| `voxtral-mini-transcribe-3-0-openrouter` | yes | yes | mistralai/voxtral-mini-transcribe-3-0 |
| `minimax-m3` | no | yes | minimax/minimax-m3 |
| `qwen3.8-27b` | no | yes | qwen/qwen3.8-27b |
| `nemotron-3-ultra-550b` | no | yes | nvidia/nemotron-3-ultra-550b-a55b |
| `step-3.7-flash` | no | yes | stepfun/step-3.7-flash |
| `ring-2.6-1t` | no | yes | inclusionai/ring-2.6-1t |
| `mistral-medium-3.5` | no | yes | mistralai/mistral-medium-3-5 |
| `rone-auto` | no | yes | openrouter/auto |
| `jev-1.13` | no | yes | typesafe/jev-1.13 |
| `jev-1.14` | no | **missing** | typesafe/jev-1.14 |
| `microsoft-decision-1` | no | **missing** | microsoft/microsoft-decision-1 |
| `microsoft-decision-1.1` | no | **missing** | microsoft/microsoft-decision-1.1 |
| `deepseek-v4.1-flash-1017-openrouter` | yes | yes | deepseek/deepseek-v4.1-flash-1017 |
| `qwen3.5-27b-openrouter` | yes | **missing** | qwen/qwen3.5-27b |
| `qwen3.6-35b-a3b-openrouter` | yes | **missing** | qwen/qwen3.6-35b-a3b |
| `gemma-4-31b-it-openrouter` | yes | **missing** | google/gemma-4-31b-it |
| `deepseek-v4-pro-0813-openrouter` | yes | yes | deepseek/deepseek-v4-pro-0813 |
| `deepseek-v4-flash-0731-openrouter` | yes | yes | deepseek/deepseek-v4-flash-0731 |
| `glm-5.2-openrouter` | yes | yes | z-ai/glm-5.2 |
| `muse-spark-open` | no | yes | meta/muse-spark-open |
| `mistral-large-4` | no | yes | mistralai/mistral-large-4-0 |
| `nemotron-3.5-super-vl` | no | yes | nvidia/nemotron-3.5-super-vl |
| `step-5-preview` | no | yes | stepfun/step-5-preview |
| `kimi-k3.1-pro-openrouter` | yes | yes | moonshotai/kimi-k3.1-pro |

Result: 19 of 25 present. 9 carry the `-openrouter` suffix; 10 are bare but confirmed OpenRouter by
the console. 6 are absent from the saved catalog: `jev-1.14`, `microsoft-decision-1`,
`microsoft-decision-1.1`, `qwen3.5-27b-openrouter`, `qwen3.6-35b-a3b-openrouter`,
`gemma-4-31b-it-openrouter`. None appear under any provider.

### Suffix convention is applied inconsistently

The same upstream supplier is named two ways. Bare IDs confirmed OpenRouter by the console that have
no `-openrouter` suffix:

`minimax-m3`, `qwen3.8-27b`, `nemotron-3-ultra-550b`, `step-3.7-flash`, `ring-2.6-1t`,
`mistral-medium-3.5`, `rone-auto`, `jev-1.13`, `muse-spark-open`, `mistral-large-4`,
`nemotron-3.5-super-vl`, `step-5-preview`.

Conversely, `qwen3.5-27b-openrouter`, `qwen3.6-35b-a3b-openrouter` and `gemma-4-31b-it-openrouter`
use the suffix while the catalog only has the `-gmi-ray` forms of those models
(`qwen3.5-27b-gmi-ray`, `qwen3.6-35b-a3b-gmi-ray`, `gemma-4-31b-it-gmi-ray`).

One catalog ID is marked `-openrouter` but is not in the console list: `deepseek-v4.1-flash-openrouter`.

## Other providers

- `rdsec-ccug` (57 IDs) is a strict subset of `rdsec`; its only OpenRouter ID is `deepseek-v4.1-flash-openrouter`.
- `litellm` mirrors the 246 `rdsec/` IDs identically, so the same gaps and the same bare-name
  inconsistencies apply there.

## What agentlaunch does with this

The catalog stores only model IDs. `launchlib/providers.py` (`model_ids`) drops the rest of each
`/v1/models` row, including any `owned_by`/supplier field, so supplier routing cannot be recovered
from agentlaunch's saved state. Any marking has to come from an external source (the console list or
an `owned_by` response).

## To close the gaps

1. Re-run `agentlaunch update rdsec` to pick up the 6 missing models, or confirm the console is
   showing models the endpoint does not serve.
2. To make supplier explicit rather than name-based, keep `owned_by` during sync and surface it in
   `agentlaunch models`. That is a provider-sync change, not this review.
