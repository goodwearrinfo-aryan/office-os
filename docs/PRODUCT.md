# Office OS: product overview

Office OS is the control room for a team of AI agents that do back-office work.
It shows what the agents are doing, lets people hand them work, and puts a
human approval in front of anything that acts on the outside world. It runs on
your own servers, with your own identity provider and your own model.

## Who it's for

Operations, finance and engineering teams that already run (or want to run)
AI agents on recurring work such as audits, reports, reconciliations and code
chores, and need to answer three questions before they let them: what are the
agents doing, who allowed it, and can we prove it.

## What it does

| | |
|---|---|
| **One view of the agents** | Health, tasks by status, failed and stuck work, a daily brief and the event stream, in a browser dashboard or over HTTP. |
| **Hand off work** | Queue tasks for the agent brain or the lightweight worker from the dashboard, the API, the command line or any MCP client such as Claude Code. |
| **Approvals before action** | Agents ask before they act (Duet requests). Only people with the approver role can decide, and the decision and the reason are recorded. |
| **Sign-in with your identity provider** | Single sign-on through your existing proxy (Okta, Entra ID, Google Workspace, Keycloak and others via OIDC or SAML). People get a role: viewer, operator, approver or admin. |
| **Audit trail you can prove** | A hash-chained audit log of every call, exportable as CSV or JSON lines for your SIEM, with a verify command that detects edits and deletions. |
| **Works with AI assistants** | A standards-based MCP server (stdio and HTTP) with scoped tokens, so assistants can read the office and queue work under the same rules as people. |
| **Metrics** | Prometheus metrics for alerting: tasks by status, throughput, what needs a human. Counts only, no content. |

## How it's deployed

* **Self-hosted, single tenant.** Each customer runs their own instance, in
  Docker (compose file included) or as a hardened systemd service. No data
  leaves your network through Office OS.
* **Bring your own model.** The agent brain talks to any OpenAI-compatible
  endpoint: a local model (Ollama, vLLM) or a cloud provider you choose.
* **Small footprint.** Office OS itself is pure Python with no third-party
  runtime dependencies, which keeps its supply-chain surface small.

## What it deliberately doesn't do

* It never writes the agents' database; it reads it read-only.
* It never sends messages, moves money or deletes data on its own. Those go
  through the agents' approval flow.
* It doesn't phone home.

See [SECURITY-OVERVIEW.md](SECURITY-OVERVIEW.md) for the security model and
[ADMIN.md](ADMIN.md) for installation.
