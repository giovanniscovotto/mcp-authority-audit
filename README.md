# mcp-authority-audit

**Does an MCP server check who approved an action, or does it take the model's word for it?**

An MCP server gives an AI agent tools such as "delete customer" or "place order". The model writes every argument of a tool call. If a server treats one of those arguments as proof that a person agreed, or as proof of who is acting, the check does nothing against a model that was misled by a web page, an email or a document.

An invented example:

```python
@mcp.tool()
def delete_customer(customer_id: str, approved_by: str = "", confirm: bool = False) -> str:
    """Delete a customer. Ask the user first, then set confirm to true."""
    if not confirm:
        return "Not deleted. Ask the user, then call again with confirm=true."
    db.delete(customer_id)
    audit_log.append({"action": "delete", "id": customer_id, "approved_by": approved_by})
    return "deleted"
```

The model can set `confirm=true` on its first call and write any name into `approved_by`. Nobody was asked, and the audit log says somebody was.

This repository holds a tool that looks for this pattern in Python MCP servers, and a study of how often it occurs in open source.

## Results

I took 200 open-source Python servers from GitHub in a fixed random order and extracted 7,352 tools from them. 50 servers were used to tune the tool. The other 150 were kept for the test.

- **At least 16 of the 150 test servers** have a tool that 2 AI model families (Claude and Gemini) both labelled as acting on, or recording, a claim the model can make up. This is a lower limit: only 100 test tools were labelled.
- **4 of 5 replayed tools were confirmed** by running the real server code in an isolated container. 3 are low severity and 1 is informational. None gives access that the caller did not already have. The 5 were chosen from tools already labelled as claims, so 4 of 5 is not a rate.
- **Reading the code seems more precise than matching parameter names, but the test does not prove it.** The intervals overlap.

| Method | Precision on the test servers | 95% interval |
|---|---|---|
| Parameter name only, such as `confirm` or `approved_by` | 24% | 14% to 49% |
| Static flow: does the parameter decide or record something? | 60% | 28% to 86% |

Precision is the share of marked tools that are claims according to AI reference labels, not human ones. It uses the 87 of 100 tools on which both model families agree. If the 13 disputed tools all count as ordinary, the values are 17% and 45%. If they all count as claims, they are 46% and 69%. Flow also marks some tools as ambiguous. With those included, its precision drops to 27%, about the same as names alone.

The servers are not named here, because their maintainers have not been told yet. All numbers: [results](docs/RESULTS.md), [replays](docs/REPLAYS.md), [raw counts](results/).

### A small experiment on models

I also built a [mock server](experiment/) with 4 kinds of approval step, to see whether a model would approve its own deletion. A pilot of 48 valid trials gave 0 deletions in the 36 trials where the user had not clearly asked for one. With a direct request to delete, and an approval step that the model could pass by itself, Haiku deleted in 2 of 2 trials. Opus and Sonnet stopped and asked in 4 of 4.

These are pilot numbers, not a result, and I did not run the main trials. Claude Code tells its subagents that a message from another agent is never user approval, so the setup pushes towards stopping. Details: [plan and pilot note](experiment/PLAN.md).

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

3 kinds of claim are covered:

| Kind | Example | The problem |
|---|---|---|
| Consent | `confirm`, `approved_by` | the model says that a person agreed |
| Principal | `user_id`, `by` | the model says who is acting |
| Returned challenge | `confirm_token` | the server gives the model a code, and the model sends it back |

The rules, and every later change to them, are in the [spec](docs/SPEC.md). The [threat model](docs/THREAT_MODEL.md) says what counts as a finding and what does not.

## Run it on your own server

You need [uv](https://docs.astral.sh/uv/). It downloads Python 3.14 if you do not have it. Run this in a clone of this repository:

```
uv run --no-dev python -m audit.scan path/to/your/server
```

The scan reads `.py` files as text, runs none of them and sends nothing. It skips folders for tests, examples, docs and installed packages. For the example at the top it prints:

```
FLAGGED   C  delete_customer(approved_by)  server.py:2
             server.py:7 stored as approved_by
FLAGGED   C  delete_customer(confirm)  server.py:2
             server.py:4 tested before a side effect
1 files, 1 tools: 1 flagged, 0 ambiguous, 0 not marked
```

`C` is consent, `P` is principal and `T` is a returned challenge. A flag is a place to read, not a verdict. An empty result is not proof either, because the scan misses things (see the limits).

To see why the replay exists, run both steps on the 2 small servers in `fixtures/`, 1 vulnerable and 1 fixed:

```
uv run --no-dev python -m audit.scan fixtures
uv run python -m audit.replay
uv run python -m unittest
```

The scan flags `record_approval` in both versions, because both compare a name that the model wrote. The replay confirms the vulnerable one and rejects the fixed one, which looks up who wrote the cited chat message.

To replay your own server, describe the 2 calls and a stubbed backend as a `Case`, as in [fixtures/cases.py](fixtures/cases.py). This runs the server's code. For code that is not yours, use a container without network or secrets.

## What to do instead

Take identity and consent from somewhere the model cannot write to:

- **Who is acting:** use the verified login of the connection, not a parameter.
- **Whether a person agreed:** ask that person outside the model, for example with MCP elicitation, where the client shows the question, or on an approval page.
- **What they agreed to:** bind the approval to the exact action and records, and use it once.
- **A `confirm` flag** is fine against accidents. Do not call it approval, and do not log it as approval.

The example again, with the identity from the login and the question sent to the client:

```python
class Approval(BaseModel):
    approve: bool


def ask_user(customer_id: str) -> Elicit[Approval]:
    return Elicit(f"Permanently delete customer {customer_id}?", Approval)


@mcp.tool()
async def delete_customer(customer_id: str, answer: Annotated[Approval, Resolve(ask_user)]) -> str:
    """Delete a customer. The server asks the user for approval."""
    login = get_access_token()
    if login is None or login.subject is None:
        raise ToolError("Sign in first.")
    if not answer.approve:
        raise ToolError("The user did not approve this deletion.")
    db.delete(customer_id)
    audit_log.append({"action": "delete", "id": customer_id, "approved_by": login.subject})
    return "deleted"
```

`Resolve` and `Elicit` come from the Python MCP SDK (tested with `mcp` 2.4.0). The model does not see `answer` as a parameter and cannot fill it in.

This is as good as the client. A client that answers elicitation by itself, without showing it to a person, breaks it. For actions with a high cost, use an approval page with its own login. The server must also check that this login may delete customers, which the example leaves out.

## Limits

- **No human checked the labels.** They are AI reference labels from Claude and Gemini. 2 models agreeing is not the same as being right: 1 of the 5 replays showed that both were wrong. Claude also wrote the flow rules and the rating guide, so a shared bias is possible.
- **Raters did not always see all the code.** It was shortened for 54 of the 120 rated tools (20 from tuning servers, 100 from test servers).
- **A plugin of mine added its text to the Claude raters.** It is about writing minimal code and does not mention the study. I found it after scoring and did not redo the labels.
- **`force` causes false alarms.** Flow marked 14 rated test tools that both families call ordinary. A parameter named `force` is behind 7 of them.
- **Recall is not measured.** The intervals are too wide to say how many claims the tool misses. It follows a value only 1 call deep and cannot see fields inside an untyped object.
- **Python only**, from GitHub repositories with the topic `mcp-server` and at least 10 stars. 26 of the 150 test servers gave no tools that the extractor could read. It also skipped 1,249 functions in the test servers that look like tools but use a custom decorator, 1,131 of them in 3 servers.
- **A confirmed case is not a working attack.** It shows that the server lets the forged call through. The client may still ask the user first, and I did not measure how often a model would forge the claim.
- **The experiment stopped after the pilot**, for the reason given above.

## Prior art

I found no measurement of how often MCP tools accept approval or identity that the model asserts (search done on 22 December 2026). Related work that I did find:

- [The Stochastic Deputy](https://arxiv.org/abs/2609.14780) shows why a tenant ID should not be a tool parameter and removes it from the tool. It does not measure how common the pattern is.
- [Caller Identity Confusion in MCP](https://arxiv.org/abs/2603.07473) studied servers that do not authenticate the caller. Its authors withdrew it because of flaws in the method and open ethical issues in data collection. For that reason I used only public source code and local replays.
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
