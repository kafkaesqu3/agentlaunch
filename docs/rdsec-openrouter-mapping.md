# rdsec model mapping: OpenRouter coverage

Source: the saved catalog in the private agentlaunch config (`~/.config/agentlaunch/config.json`),
provider `rdsec` (246 model IDs). Read-only review; no live endpoint calls were made because the
stored `rdsec` credential is an sbx proxy placeholder, not a host token.

## Deterministic result

Model IDs that name OpenRouter in the catalog. These are the only mappings provable from stored data.

| Model ID | Notes |
| --- | --- |
| `deepseek-v4-flash-0731-openrouter` | |
| `deepseek-v4-pro-0813-openrouter` | |
| `deepseek-v4.1-flash-1017-openrouter` | current session model |
| `deepseek-v4.1-flash-openrouter` | |
| `glm-5.2-openrouter` | |
| `kimi-k3.1-pro-openrouter` | |
| `voxtral-mini-transcribe-3-0-openrouter` | speech-to-text |
| `voxtral-small-transcribe-3-0-openrouter` | speech-to-text |

8 of 246.

## Inferred (not provable from stored data)

The catalog stores only model IDs during sync (`launchlib/providers.py`, `model_ids` drops the rest
of the `/v1/models` row, including any `owned_by` field). Other suffix conventions in the catalog
identify a supplier, and the same pattern suggests OpenRouter for the bare forms where an explicit
variant exists. This is inference, not stored fact.

| Unsuffixed ID | Equivalent explicit ID |
| --- | --- |
| `deepseek-v4-flash-0731` | `deepseek-v4-flash-0731-openrouter` |
| `deepseek-v4-pro-0813` | `deepseek-v4-pro-0813-openrouter` |
| `deepseek-v4.1-flash-1017` | `deepseek-v4.1-flash-1017-openrouter` |
| `deepseek-v4.1-flash` | `deepseek-v4.1-flash-openrouter` |
| `glm-5.2` | `glm-5.2-openrouter` |
| `kimi-k3.1-pro` | `kimi-k3.1-pro-openrouter` |

Not resolvable by naming: 147 IDs with no supplier suffix (e.g. `claude-sonnet-5`,
`gpt-5.4-mini`, `gemini-3.5-flash`, `mistral-large-4`), plus different-looking variants such as
`deepseek-v4.1-flash-1017-dbs` and `claude-4.7-opus-v1-gateway`.

## Other providers

- `rdsec-ccug` (57 IDs) is a strict subset of `rdsec`; its only OpenRouter ID is `deepseek-v4.1-flash-openrouter`.
- `litellm` carries the same 246 IDs with an `rdsec/` prefix plus `dgx/` and `mother/` models; the
  OpenRouter set is identical. It is a gateway in front of the same deployments, so it does not add
  supplier information.

## To complete the mapping

Need one of:

- a host credential or endpoint response exposing supplier/`owned_by` metadata for the unsuffixed IDs, or
- an authoritative rdsec routing table mapping model IDs to suppliers.
