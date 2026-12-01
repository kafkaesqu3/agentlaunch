# Changelog

## Unreleased
- Open Bash in the sbx or Docker guest after a harness exits, instead of returning straight to the host.
- Fall back to the harness's own login when a provider credential is missing, instead of failing the launch.
- Name sbx sandboxes `sbx-<folder>-<6-char hash>`, using only the workspace folder (not the whole Windows path under WSL).
- Add `launch --internet` to request broad sbx network access for one launch without saving the policy.
- Convert kit and workspace paths with `wslpath -w` when `sbx` is a Windows executable (WSL).
- Report a missing sbx kit with the `AGENTLAUNCH_KIT` hint.
- `--sbx` without a saved sbx credential now falls back to the native login (or explains the fix when a profile is chosen explicitly) instead of failing inside the guest.
