# Selecting agentenv variants in agentlaunch

Status — proposed launcher contract, pending user and agentenv maintainer approval.

Source — agentenv `variants` commit `c184b55`, in `sbx-variants-f71148` at review time.
Read the original handoff with `sbx exec sbx-variants-f71148 cat docs/agentlaunch-variants.md`.
The same commit contains `docs/superpowers/specs/2026-12-05-composable-layers-design.md`
and `docs/layer-pilots.md`.

## Decisions made by the user

Agentlaunch owns the TUI and the setup flow. Users can select multiple configurations, blend
development and browsing, and choose different developer environments. A selection can supply
MCPs, plugins, skills, and shell installation steps. Agentenv owns the catalog, resolution,
harness configuration, and provisioning invoked by the launcher.

## Configuring a launch

Open the proposed `agentlaunch tui` to pick harness, runtime, provider profile, and model.
Choose any number of named variants and extra layers, starting on base. A variant is a named recipe
with one parent. A layer supplies a reusable capability. Both the TUI and CLI submit the same
selection. Launch from the picker with an empty selection to request base explicitly. Existing
direct launches without variant options, including bare `agentlaunch`, keep their current behavior.

For example, `agentlaunch codex --sbx --variant development --layer scraping` would request
developer tools, review instructions, scraping, and the browser required by scraping. Show the
source of each layer. Toggling scraping off drops browsing when its only origin was scraping.
Selecting browsing explicitly keeps it when scraping is removed. A user can also blend two
recipes. Agentenv combines compatible parent contents and settings under one effective parent.

Editing previews the work. Inspect shows contributions for the selected harness. Before launch these
are expected capabilities. On inspection of a provisioned environment, show enabled plugins, skill
discovery paths, and discrepancies caused by mounted configuration or the chosen harness entry
point. Offer MCP group enrollment separately for this session. Agentenv already discovers groups
for `agentenv mcp list`. Request group IDs and labels from that discovery path and enroll the
chosen IDs as the selected harness starts in its runtime. If discovery fails, show the error and
allow a launch without groups. Show “selected” until the harness reports a successful connection
to that group in the running session. A reachable catalog alone establishes group availability.

**Launch** uses the selection once. Identify any provisioning in the action label, such as **Build
and launch**. Delegate software installation, including layer-owned scripts, to agentenv for the
chosen target. Pass the existing provider/model routing when starting the harness. **Save variant**
asks agentenv to write the reusable recipe to a user-controlled catalog. The recipe records the
parent, layer selections and settings. Provider, model and session MCP groups are launch choices.
For the proposed scriptable CLI, an explicit selection launches when ready. If provisioning is
needed, exit with the agentenv provisioning invocation and selection details. An incompatible
explicit VM name also exits with an explanation. Neither case needs a stdin prompt.

## Proposed contract for parallel work

These JSON files pair one input with one expected output. The envelopes are test data. The fields
inside `request` and `response` are the proposed messages. The fixtures describe an illustrative
Linux sbx catalog for Codex. Revisions, identities, settings, and kit paths are fixture values.

- Populate the picker with variants and layers available for this harness and runtime.
  Retain the returned catalog revision across edits. [Catalog example][catalog]
- Render origins and capabilities, inspect readiness, and select the workload and ordered
  mixins for a launch. [Development with scraping][blend]
- Show the setting, both contributing recipes and their values. Let the user remove one
  selection and resolve again. [Incompatible developer recipes][conflict]

[catalog]: ../../../tests/fixtures/variants/catalog.json
[blend]: ../../../tests/fixtures/variants/development-scraping.json
[conflict]: ../../../tests/fixtures/variants/browser-conflict.json

`catalog` and `resolve` are read-only. Agentlaunch sends runtime, harness, selected IDs, and the
discovered catalog revision to resolve. Empty selection means base. Reject an unavailable revision
and offer to refresh the picker. A conflict is a valid response that disables launch. An unavailable
resolver, malformed output, or unknown message version should report the error and keep the draft.
Launching an explicit selection requires a successful result for the current draft.

Agentenv expands inheritance and dependencies, validates settings, and orders each dependency before
its consumer. Each effective layer appears once, with all its applicable origins. A required
contribution unsupported on the target is a resolution error. Agentenv projects optional
harness-specific contributions onto the selected harness. The launcher displays the returned
capabilities and delegates install commands to agentenv.

The resolved identity is opaque to agentlaunch. At the same pinned inputs, equivalent recipes,
reordered flags, and repeated IDs yield the same identity. Origins can differ. Agentenv accounts
for effective parent contents, layer revisions, settings, target and provisioned contents. A
changed browser binary must yield a different identity. Provider profile, model, session MCPs,
local artifact availability, and recipe display name are independent of that identity.

### Using the examples from each repository

The pilot catalog revision `pilot-1` uses parent `base-1` and version `1` for each layer.
`development` adds developer and code-review. `web-tools` adds scraping, which requires browsing.
Browsing defaults to Chromium. `chromium-dev` and `firefox-dev` extend development with browsing
and explicitly set its browser to their respective values.

1. Agentlaunch can replay these examples at its agentenv adapter while agentenv implements the
   resolver. Mock that boundary in launcher tests. Keep the layer graph and installer in agentenv.
2. In agentenv, use the inputs and expected fields as resolver conformance cases. Resolve
   `development + web-tools` in both orders and with a duplicate explicit browsing selection.
   Compare the effective identity with the success case and verify origins for each request.
   Reverse the two conflicting recipes and check the same setting and source/value pairs.
3. With the real resolver, select development plus scraping in the TUI and save it. Save returns the
   recipe name and the catalog revision containing it. Resolve the saved name and the original
   one-off selection through the CLI at that returned revision. Compare both identities with the
   TUI preview when the pinned parent and layer contents are unchanged. Verify one browser payload.
   Exercise Docker and sbx launches separately and inspect the native host record for the harness.

## Runtime integration

- **sbx first.** Hand the resolved workload plus ordered mixins, or the published kit set, to
  sandbox creation. The verified sbx v0.54.1 syntax takes the workload as the primary kit and one
  experimental `--kit REF` per mixin. Translate local kit paths as with the primary kit.
  Include the resolved identity in automatic VM selection. Record it with the VM ID and preserve
  it when marking policy ready. On explicit selection, also check named VMs. For a mismatched or
  unknown identity, show the existing VM and offer a distinct compatible VM. Preserve the old VM
  and its conversations. Reopens without variant options retain the existing lookup.
- **Docker.** Run the resolved image reference. If the image is missing, show whether agentenv
  can build or pull it and label the action accordingly. After provisioning, check the artifact
  identity before launching. Inspect baked inventory and effective mounted configuration separately.
- **Host.** Compare against the agentenv install record for the requested harness. Show what an
  explicit install would change on mismatch. Use the provisioned Claude settings plus the existing
  launch routing overlay. Reading the static base settings over a variant can hide selected config.
  A provisioned VPS uses the host path on that machine.
- **Inside a guest.** Report the recorded environment and use the existing guest launch path.
  Direct a request to change the environment back to the host launcher. Keep sbx credentials in
  the existing proxy-managed flow. Catalogs, installer scripts and host secrets stay out of the
  guest launch packet.

## Launcher adapter for the pilot

`agentlaunch tui` and `agentlaunch preview` invoke `agentenv variant catalog --json` and
`agentenv variant resolve --json` on PATH. Each invocation sends the fixture's request object on
stdin and expects its response object on stdout. A successful exchange exits zero, including a
structured conflict. Transport and request errors exit nonzero with a diagnostic on stderr.
The scriptable preview exits zero for a resolved selection and nonzero for a conflict or error.
The fixture replay executable in `tests/fixtures/variants/bin` exercises this proposed transport.

## Open decisions

The example messages document the pilot. The exact agentenv command transport, writable catalog
discovery, and provisioning/inspection responses for missing artifacts and host installs still
need agreement with the agentenv maintainer. The agentenv owner also decides how existing native
installs migrate to the new base. These decisions can proceed alongside the picker and resolver.
