# agentlaunch scope

## Problems addressed

Launch Claude Code, Codex, or OpenCode in the current workspace with the chosen
endpoint, credentials, and models. Avoid repeating provider setup across harnesses,
the host, disposable Docker containers, and persistent sbx microVMs.

## Design principles

- Keep profiles harness-agnostic. Choose the harness and runtime at launch.
- Keep agents/harnesses model agnostic. Should be able to easily switch out models/model providers, and ensure each agent harness has up-to-date models in its config from whats available on the remote provider. 
- Keep secrets away from agents running in sbx
- Own launch-time configuration, model catalog sync, workspace access, and sandbox network policy.
- Use agentenv for harness installation, images, and sandbox kits. Model serving belongs upstream.

## Primary use cases

Agents SHOULD run in docker sandboxes (sbx) most of the time. 

Docker is still here but generally, sbx will be used to create and manage microVMs. 

## Feature review

Before adding a feature, name the concrete launch problem and explain why agentlaunch
should own it. Route provisioning to agentenv, inference to the provider, and agent
behavior to the harness. Defer proposals without a clear launcher responsibility.



# Rules

Dont make changes to your sister project agentenv. Tell me when the fix requires changing the agentenv, and describe what is needed for the other agent

# Developing

Git commit when you are done implementing a task