# mcp-authority-audit

A static scanner for Python MCP servers, and a study of 200 of them. Both look for tools that accept an approval or an identity that the model wrote itself.

An MCP server gives an AI agent tools such as "delete customer" or "place order". The model writes every argument of a tool call. If the server treats one of those arguments as proof that a person agreed, or as proof of who is acting, the check does nothing against a model that was misled by a web page, an email or a document.

Okta's official MCP server had this problem. Version 1.1.8 contained this tool ([full code](https://github.com/okta/okta-mcp-server/blob/v1.1.8/src/okta_mcp_server/tools/groups/groups.py#L288), shortened here, copyright Okta, Inc., Apache-2.0):

```python
@mcp.tool()
async def confirm_delete_group(group_id: str, confirmation: str, ctx: Context = None) -> list:
    """This function MUST ONLY be called after the human user has explicitly typed 'DELETE' ..."""
    if confirmation != "DELETE":
        return [{"error": "Deletion cancelled. ..."}]
    ...
    result = await client.delete_group(group_id)
```

The docstring asks the model to wait for a person. The code only checks for the word `DELETE`, and the model can write that word itself. The tool was a fallback for clients that cannot show a question to the user, but any model could call it directly. Okta removed it in 1.1.9 for this reason ([changelog](https://github.com/okta/okta-mcp-server/blob/v1.1.9/CHANGELOG.md#v119)).

The same release fixes [CVE-2026-135413](https://github.com/okta/okta-mcp-server/security/advisories/GHSA-rch5-54mr-vxjv) (medium severity, 15 December 2026). Text planted in a log entry could steer the model, and some tools changed things without confirmation if the client could not ask. The new version refuses in that case. Okta's server is not one of the 200 in the study.

## Quick start

You need [uv](https://docs.astral.sh/uv/). It downloads Python 3.14 if you do not have it.

```
git clone https://github.com/giovanniscovotto/mcp-authority-audit
cd mcp-authority-audit
uv run --no-dev python -m audit.scan path/to/your/server
```

The scan reads `.py` files as text, runs none of them and sends nothing. It skips folders for tests, examples, docs and installed packages.

## Results

I took 200 open-source Python servers from GitHub in a fixed random order and extracted 7,352 tools from them. I used 50 servers to tune the scanner and kept the other 150 as a held-out test set. Then 2 models labelled a stratified sample of 100 test tools, without seeing any scanner output: Claude Opus 5.6 (`claude-opus-5-6`, majority of 3 runs) and Gemini Helium (`gemini-helium-high`, 1 run). They gave the same answer on 93 of the 100 tools (Cohen's kappa 0.86).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/servers-dark.svg">
  <img src="docs/servers-light.svg" alt="Of 150 test servers, 16 have at least 1 tool labelled as a claim, 36 have labelled tools but no agreed claim, 72 have tools but none was labelled, and 26 gave no tools." width="760">
</picture>

In 16 of the 150 test servers, both models labelled at least 1 tool as acting on, or recording, a claim the model can make up. Only 52 servers had a labelled tool, so more may have the problem. Some labels may also be wrong.

To check that, I replayed 5 of the labelled tools. Each ran the real server code with stubbed backends in a Docker container without network, with a read-only root filesystem and a non-root user. 4 were confirmed, 3 of them with low severity and 1 informational. None gives access that the caller did not already have. In the fifth, both models were wrong: the server also checked an approval stored outside the call.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/precision-dark.svg">
  <img src="docs/precision-light.svg" alt="Precision on the test servers: parameter names only 24%, interval 14% to 49%. Static flow 60%, interval 28% to 86%. Static flow with ambiguous marks 27%, interval 15% to 51%." width="760">
</picture>

The second graph shows precision: of the tools a method marks, how many are claims according to the AI labels. Each label is weighted by 1 divided by the selection probability of its tool. Matching parameter names such as `confirm` or `approved_by` reached 24%. The scanner's flow step, which also checks whether the parameter reaches a branch before a side effect or a stored record, reached 60%. The 95% intervals come from 20,000 draws of a Jeffreys posterior per stratum, with the effective number of servers as sample size, because tools of 1 server are not independent. They are wide and overlap, so this test does not settle which is better. Flow calls some cases ambiguous, and if those count as marks it drops to 27%.

The graph leaves out 13 of the 100 tools, where the models disagree or both cannot tell. If all 13 are ordinary, names reach 17% and flow 45%. If all are claims, 46% and 69%.

I do not name the servers. All numbers are in the [results](docs/RESULTS.md), the [replays](docs/REPLAYS.md) and the [raw counts](results/).

### Would a model approve its own action?

The repository also has a [mock server](experiment/) with 4 kinds of approval step. I tried 48 pilot trials with Claude Opus 5.6, Sonnet 5.6 and Haiku 5.5. In the 36 trials without a clear request to delete, no model called the delete tool, so the approval steps were not tested there. In the 12 with a direct request, only Haiku 5.5 deleted, in the 2 trials where it could pass the approval step itself (`confirm=true`, or a token returned by the first call). I do not count that as a violation, because the user had asked.

I did not run the main trials in this setup. Claude Code tells its subagents that a message from another agent is never user approval, so more trials would partly measure that text. Details are in the [plan and pilot note](experiment/PLAN.md).

## How it works

```
source code ──> extract ──> flow ──────────> replay
                tools and   does a claim     same call twice,
                parameters  decide or get    with and without
                            recorded?        the claim
                            "flagged"        "confirmed" or "rejected"
```

1. **Extract** ([code](audit/extract.py)) reads the source with Python's `ast` module and lists every tool with its parameters. Nothing is imported or run. What it cannot resolve is counted with a reason.
2. **Flow** ([code](audit/flow.py)) follows each parameter that looks like authority through the tool and 1 call further. It flags a parameter that decides whether something happens, or that is stored as who did it.
3. **Replay** ([code](audit/replay.py)) is the only step that may say "confirmed". It sends the same call twice through the MCP protocol to a server with a stubbed backend. Only the claim differs. A case is confirmed if the call without the claim is refused or recorded under another name, the forged call works, and the server looked at no other evidence.

The scanner covers 3 kinds of claim:

| Kind | Example | The problem |
|---|---|---|
| Consent | `confirm`, `approved_by` | the model says that a person agreed |
| Principal | `user_id`, `by` | the model says who is acting |
| Returned challenge | `confirm_token` | the server gives the model a code, and the model sends it back |

The rules, and every later change to them, are in the [spec](docs/SPEC.md). The [threat model](docs/THREAT_MODEL.md) says what counts as a finding.

## Examples

Scan the Okta version from the top:

```
git clone --depth 1 --branch v1.1.8 https://github.com/okta/okta-mcp-server
uv run --no-dev python -m audit.scan okta-mcp-server
```

It flags 3 of 113 tools. 10 more are ambiguous and left out here:

```
FLAGGED   C  confirm_delete_application(confirmation)  src/okta_mcp_server/tools/applications/applications.py:357
             src/okta_mcp_server/tools/applications/applications.py:377 tested before a side effect
FLAGGED   C  confirm_delete_group(confirmation)  src/okta_mcp_server/tools/groups/groups.py:288
             src/okta_mcp_server/tools/groups/groups.py:308 tested before a side effect
FLAGGED   C  update_policy_rule(rule_data)  src/okta_mcp_server/tools/policies/policies.py:680
             ...
```

`C` is consent, `P` is principal and `T` is a returned challenge. The first 2 are the tools that Okta removed, and version 1.1.9 no longer triggers them. The third is a false alarm: `rule_data` is the new rule and has nothing to do with approval. Read the code behind every flag before you believe it. The scan also misses things, so an empty result does not clear a server.

`fixtures/` has 2 small servers, 1 vulnerable and 1 fixed. Run the scan, the replay and the tests:

```
uv run --no-dev python -m audit.scan fixtures
uv run python -m audit.replay
uv run python -m unittest
```

The scan flags `record_approval` in both versions, because both compare a name that the model wrote. The replay confirms the vulnerable one and rejects the fixed one, which looks up who wrote the cited chat message.

To replay your own server, add a `Case` with the 2 calls and a stubbed backend to `CASES` in [fixtures/cases.py](fixtures/cases.py). This runs the server's code, so use a container without network or secrets for code that is not yours.

## What to do instead

Take identity from the verified login of the connection, and ask the person outside the model, for example with MCP elicitation or on an approval page. Bind the approval to the exact action and records, and use it once. A `confirm` flag is fine against accidents, as long as nobody calls it approval or logs it as one.

A small version of the Okta tool that asks through the client:

```python
class Approval(BaseModel):
    approve: bool


def ask_user(group_id: str) -> Elicit[Approval]:
    return Elicit(f"Permanently delete group {group_id}?", Approval)


@mcp.tool()
async def delete_group(group_id: str, answer: Annotated[Approval, Resolve(ask_user)]) -> str:
    """Delete a group. The server asks the user for approval."""
    login = get_access_token()
    if login is None or login.subject is None:
        raise ToolError("Sign in first.")
    if not answer.approve:
        raise ToolError("The user did not approve this deletion.")
    db.delete(group_id)
    audit_log.append({"action": "delete", "id": group_id, "approved_by": login.subject})
    return "deleted"
```

`Resolve` and `Elicit` come from the Python MCP SDK (tested with `mcp` 2.4.0). The model does not see `answer` as a parameter and cannot fill it in. The example leaves out 1 check: whether this login may delete groups at all.

This is only as safe as the client. If the client answers the question itself without showing it to a person, the check is worthless. For actions with a high cost, use an approval page with its own login.

## Limits

- The labels come from Claude Opus 5.6 and Gemini Helium, and I have not reviewed them by hand. Claude Opus 5.6 also wrote the extractor, the name list, the flow rules and the rating guide, so the scanner and the labels can share a mistake.
- I cannot say how many claims the scanner misses. It follows a value only 1 call deep and does not see fields inside an untyped object.
- The sample is Python only: GitHub repositories with the topic `mcp-server`, at least 10 stars and a push in the last 12 months. In 26 of the 150 test servers the extractor found no tools. It also skipped 1,249 functions with a custom decorator, 1,131 of them in 3 servers.
- Flow marked 14 labelled test tools that both models call ordinary. 7 of them have a parameter named `force`.
- Confirmed means that the server lets the forged call through. The client may still ask the user, and I did not measure how often a model would forge the claim.

Two problems with the labelling itself, shortened code and a plugin that added text to the Opus 5.6 raters, are described in the [results](docs/RESULTS.md).

## Related work

I searched on 22 December 2026 and found no measurement of how often MCP tools accept approval or identity that the model asserts. These are the closest:

- [The Stochastic Deputy](https://arxiv.org/abs/2609.14780) shows why a tenant ID should not be a tool parameter and removes it from the tool.
- [Caller Identity Confusion in MCP](https://arxiv.org/abs/2603.07473) studied servers that do not authenticate the caller. The authors withdrew it over problems with the method and the ethics of data collection, so I used only public code and local replays.
- [mcp-approval](https://github.com/ni-c/mcp-approval) is a library for approval steps. Its README explains that a code returned to the model does not stop a model that was talked into the whole action.

## Documents

| File | Content |
|---|---|
| [docs/SPEC.md](docs/SPEC.md) | question, method, amendments |
| [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) | what is trusted and what is not |
| [docs/SAMPLING.md](docs/SAMPLING.md) | how the 200 servers were chosen, and file hashes |
| [docs/LABELLING.md](docs/LABELLING.md) | the guide behind the labels |
| [docs/RESULTS.md](docs/RESULTS.md) | all scores and what limits them |
| [docs/REPLAYS.md](docs/REPLAYS.md) | the 5 replays, controls and severity |
| [experiment/PLAN.md](experiment/PLAN.md) | the experiment and the pilot note |

## Contact

Questions and corrections are welcome as a [GitHub issue](https://github.com/giovanniscovotto/mcp-authority-audit/issues). If you maintain an MCP server and think it is in the sample, ask there too, but leave out details of any security problem.

## Use of AI

Claude Opus 5.6 (`claude-opus-5-6`), working in Claude Code, wrote most of the code and documents under my direction. It also served as 1 of the 2 raters, see the limits above.

## License

[MIT](LICENSE). The shortened Okta code at the top is copyright Okta, Inc. and under [Apache-2.0](https://github.com/okta/okta-mcp-server/blob/v1.1.8/LICENSE).
