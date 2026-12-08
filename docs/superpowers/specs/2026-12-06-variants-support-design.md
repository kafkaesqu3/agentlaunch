# Selecting agentenv variants in agentlaunch

Status on 2026-12-08 — the picker and CLI use agentenv's released v1 resolve/build protocol.
The direct sbx host acceptance check found an artifact path compatibility issue described below.

## Launch flow

Agentlaunch owns the workspace, harness, runtime, provider, model and selection UI. Agentenv owns
the layer graph, configuration, installer scripts and prepared artifacts. The feature lets the
user blend environments such as development and browsing while retaining normal launch settings.

The picker discovers the bundled `lib/agentenv/catalog.json` relative to the `agentenv` executable
selected on PATH. Each edit sends the selected harness, target and repeated variant/layer flags
to `agentenv variant resolve --json`. The picker displays ordered layer origins, settings, expected
capabilities and artifact availability. It preserves the draft if resolution fails or the catalog
changes. Refresh accepts the new catalog. Structured errors include the agentenv diagnostic.

Entering `launch` calls `agentenv variant build --json` with the same selectors. The launcher
checks the returned target, harness, environment ID, previewed build ID when available, and ready
artifact. sbx receives the local kit directory as its primary workload. Docker receives the
inspected image ID. Both paths use the existing profile, credential, workspace and shell handling.
Headless callers can use `preview` or provide the selectors directly to `launch`.

The automatic sbx name includes the kit path, which incorporates effective selection and build
inputs. The VM record includes its kit and VM ID. When an explicit kit is requested, a named VM
with an unknown or different kit requires a different name. Older implicit launches retain
their existing lookup. Host builds are outside the agentenv v1 build contract.

## Host acceptance

On the Windows sbx v0.54.1 host, the launcher ran from a temporary project in WSL with the
`tools/` directory from agentenv commit `bbf6e24` first on PATH. The TUI resolved and built
`development` plus `scraping` for Codex. sbx accepted the returned path as its primary kit and
built image `sbx-kit-src:spec-87080464fcec` in 3m03s. VM creation then returned HTTP 400
with `unknown agent "<build hash>" (built-in agents only in this release)`. The agent name shown
by sbx was the final component of the kit directory.

For the control, an unchanged copy at a path ending in `shell` selected the same cached image,
mounted the temporary project and started Codex 0.174.0. A second launch through the TUI used a
test adapter that delegated resolve and build to the original executable and substituted only
that reference in its JSON. The launcher reopened the control VM and ran `codex --version`.
Inside the control VM, `agentenv variant installed --verify --json` returned exit zero and
the same environment ID the TUI had displayed:

```text
sha256:d7646bda40949599aad3487a4c454c77a03b88617f55a84164190af0c2f5a428
```

The installed inventory included Chromium, `superpowers@superpowers-dev`, the scraping and
mcpjungle skills, and `codex review`. The fix belongs in agentenv's kit packaging. A path such
as `kits/<environment-id>/<build-id>/shell` preserves selection identity while supplying a
supported agent name. Re-run the TUI with the real executable after packaging changes.

## Fixtures and remaining work

Launcher tests replay v1 responses for a [base selection][base], a [successful blend][blend],
and a [settings conflict][conflict]. The [picker test catalog][catalog] includes the locale
conflict recipes from agentenv's test suite.

[base]: ../../../tests/fixtures/variants/base.json
[blend]: ../../../tests/fixtures/variants/development-scraping.json
[conflict]: ../../../tests/fixtures/variants/browser-conflict.json
[catalog]: ../../../tests/fixtures/variants/lib/agentenv/catalog.json

The original agentenv handoff is `docs/agentlaunch-variants.md` and the implemented protocol is
`docs/variant-resolver.md` on its variants branch. The handoff also proposes saving reusable
recipes, selecting session MCP groups and inspecting effective capabilities under mounts.
A saved recipe should reopen with the same environment ID as its one-off equivalent when the
parent and layers match. A session MCP group needs a successful connection check before the
picker can report it as connected. These capabilities are tracked in the [roadmap][roadmap].

[roadmap]: ../../../ROADMAP.md
