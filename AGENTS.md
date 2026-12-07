# agentlaunch

Launch Claude Code, Codex, or OpenCode in the current workspace with the chosen endpoint,
credentials, and models, on the host, in a disposable Docker container, or in a persistent sbx
microVM, without repeating provider setup for each.

## Scope

- Profiles are harness-agnostic; the harness and runtime are chosen at launch.
- Harnesses are model-agnostic: switching models or providers is cheap, and each harness's model
  list matches what the provider serves now.
- Secrets stay out of sbx guests.
- agentlaunch owns launch-time configuration, model catalog sync, workspace access, and sbx
  network policy. sbx is the primary runtime; Docker remains supported.
- Harness installation, images, and sandbox kits belong to the sibling project agentenv. Model
  serving belongs to the provider.

Before adding a feature, name the concrete launch problem and why agentlaunch should own it.
Route provisioning to agentenv, inference to the provider, and agent behavior to the harness.
Defer proposals without a clear launcher responsibility.

## Rules

- Do not change agentenv (`../agentenv`). When a fix needs it, say so and describe what the
  agentenv agent must do.
- Keep the main checkout on `main`; other tools link to it. Do branch work in a `git worktree`.
- Track deferred work in `ROADMAP.md` and user-visible changes in `CHANGELOG.md`.
- Commit when a task is done.

## Checks

- Tests: `python3 -m unittest discover -s tests`
- Lint: `uvx ruff check .`
