# Changelog

## Unreleased
- Run sbx launches from a linked Git worktree (Orca, `git worktree add`) on an `sbx create --clone` of the main checkout, so git works inside the sandbox. The worktree's branch is checked out at launch, and the agent's commits are fast-forwarded into the worktree on exit.
- Name sbx sandboxes `sbx-<folder>-<6-char hash>`, using only the workspace folder (not the whole Windows path under WSL).
- Add `launch --internet` to request broad sbx network access for one launch without saving the policy.
- Convert kit and workspace paths with `wslpath -w` when `sbx` is a Windows executable (WSL).
- Report a missing sbx kit with the `AGENTLAUNCH_KIT` hint.
- `--sbx` without a saved sbx credential now falls back to the native login (or explains the fix when a profile is chosen explicitly) instead of failing inside the guest.
