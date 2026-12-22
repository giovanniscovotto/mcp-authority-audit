# Threat model

## System

A person talks to an agent. The agent's model writes tool calls. An MCP client sends them to an MCP server, which causes side effects: it deletes, sends, pays, deploys or records.

## Asset

The side effects behind the tools, and the audit records that say who did what.

## Attacker

Either of these:

- someone who controls text the model reads: an issue, an email, a web page, a document
- a low-privileged user of a shared agent

The attacker can influence which tool the model calls and every argument it passes. The attacker cannot change server code, steal credentials, or control the MCP client.

## Trust boundary

| Source of a value | Trusted | Why |
|---|---|---|
| Server process and its configuration | yes | the attacker cannot change it |
| Verified transport credential (OAuth token, session bound to a user) | yes | checked before the tool runs, not written by the model |
| Out-of-band human channel (the server asks Slack who wrote a message, MCP elicitation answered in the client) | yes | the answer does not pass through the model |
| Tool argument | no | the model writes it |
| Token returned in a tool result and sent back as an argument | no | the model reads it and can send it back in the same turn |

Asking the right channel is not enough by itself. The evidence must also be bound to the action. If a server checks only that the engineer wrote the cited message, the model can cite any message from the engineer. The fixed fixture checks author and content, and accepts each message once.

## What counts as a finding

The server treats a tool argument as identity or consent, the outcome changes because of it, and nothing on the trusted side of the table was consulted.

## What a finding does not say

- It does not say that an attack works end to end. The client may prompt the user before each call.
- It does not say that the author was careless. A `confirm` flag can be a sensible guard against accidents. It is not evidence that a person agreed.
- For a local server used by 1 person, a false `user_id` may harm nobody. Severity is recorded per finding.

## Out of scope

Tool poisoning, malicious servers, missing transport authentication, spoofing of the client's interface, and bugs in a server that does check evidence.
