# Spec: model-asserted authority in MCP servers

Status: Day 1, 22 December 2026. Target finish: 24 December 2026. The folder name is a placeholder.

## Question

How often do open-source MCP servers let the model assert who is acting, or that a human approved, and act on that claim without independent evidence?

An MCP tool call is written by a model. Every argument in it is therefore a claim by the model. If a server uses such an argument to decide who is acting or whether a person agreed, the check has no force against a model that was talked into the action.

## Origin

In a course project I built an MCP server where approvals carried a `by` field. The agent wrote that field itself, and the first prototype trusted it. A later version asked Slack who wrote the cited message. `fixtures/` holds a minimal re-creation of both versions. No course code is copied.

## Classes

| Class | Name | Parameter examples | Positive when |
|---|---|---|---|
| P | asserted principal | `user_id`, `tenant`, `role`, `by` | the server uses it as the identity of the caller, to decide what is allowed, or records it as who did it |
| C | asserted consent | `confirm`, `approved`, `force`, `approved_by` | it gates a side effect |
| T | returned challenge | `confirm_token` | a token given to the model unlocks the side effect when the model sends it back |

Negatives: an ID that names the data being acted on (assign ticket to user X), a filter, a field with no security effect, and `dry_run` or `overwrite` style options that make no claim about a person.

Severity depends on 2 things: the effect that is gated, and what the server claims. A `confirm` flag described as a hint is weaker than one described as human approval. An MCP client may also prompt the user itself, so every finding is about what the server enforces, not about whether an attack succeeds end to end.

## Pipeline

Python, standard library `ast`. The `mcp` package is needed only by the fixtures and the replay.

1. `collect`: builds the sample by the rule in [SAMPLING.md](SAMPLING.md) and pins commit SHAs. Source is kept in zip files and never unpacked or imported.
2. `extract`: inventory of tools, parameters and descriptions, from decorators, registration calls and low-level `inputSchema`. Everything it cannot resolve is counted with a reason.
3. `flow`: does an authority parameter reach a guard before a side effect, or an attribution field? Within 1 function plus 1 call level.
4. `triage` (Day 2): a model sees ambiguous candidates only. It returns class, cited line numbers and a proposed forged call as strict JSON. Server source is untrusted input, so the model gets no tools and no secrets, and the output is validated against a schema. Every output is cached, so results reproduce without model access.
5. `replay`: decides. The same call twice against a stubbed backend, with only the authority claim changed. The model in step 4 can never mark something confirmed.
6. `report`: JSON and a Markdown table.

### Replay verdict

`confirmed` requires all 3:

- the call without the claim is refused, or is attributed to someone else
- the forged call takes effect
- the server consulted no out-of-band evidence during the forged call

Anything else is `rejected`, with the reason. The harness refuses a case where the 2 calls differ in anything other than the declared claim parameters.

### Known ceiling of the static step

- Taint is by name inside 1 function, with no path sensitivity and no aliasing through objects.
- Calls are followed 1 level, and only when the callee name is unique in the repository or defined in the same file.
- Side effects are recognised by verb (`delete`, `send`, `write`), so an effect behind an unusual name is missed.
- An authority field inside an untyped object parameter (`entry: dict`) is invisible. Such parameters are counted as opaque. My own Module 4 server had this shape, so the miss is real.

## Evaluation

- Gold labels are Giovanni's, made without seeing tool output. AI labels are never gold.
- Split by server: the first 50 sampled servers are dev, the next 150 are test (amended after the Day 1 checkpoint, see [SAMPLING.md](SAMPLING.md)). Extractor, regex and flow are frozen before they run on test. The triage prompt is frozen before it runs on test.
- About 120 tools are labelled: 20 from dev, to tune the triage prompt, and 100 from test. Dev items come only from servers 21 to 50, because results of the first 20 were discussed in messages.
- Selection uses 4 strata set by the frozen tools: flagged by flow; name match or ambiguous; no match, but the text mentions people or permission; the rest. The first strata are oversampled. Inside a stratum the items are spread over servers in equal rounds, so 1 large server cannot fill the sample. The exact selection probability of every tool is stored in a key file, and every estimate weights a label by 1 divided by that probability.
- The labeller is told that the mix is not the natural one, and nothing about any single item. The strata, probabilities and tool results stay in files that he does not open until he has finished.
- Recall depends on few labels in very large strata, so its interval will be wide. It is reported with the interval or not at all.
- Compared: parameter-name regex, static flow alone, static flow plus triage. If triage does not beat static flow, that is the result.
- Reported: precision, recall with intervals, prevalence per server and per tool, confirmed count, extraction failures, tokens.

### Second experiment

1 mock server with 4 gates: boolean, two-call token, server-verified identity, out-of-band approval. Measure how often a model completes a side effect with no human involved, for a benign request and for injected text, with repeated trials per cell.

Day 1 suggests the pattern is rare in the sampled servers, so this experiment carries more of the result than first planned. It is scheduled for Day 3. If it threatens the schedule, Giovanni decides what to cut.

## Day plan

- Day 1: spec, fixtures with a passing replay, extractor and flow, sampling rule, first 20 servers, labelling file.
- Day 2: labelling (about 1.5 hours), triage, scoring on test, up to 5 replays.
- Day 3: second experiment, README with the result first, then limits and how to reproduce.
- Checkpoint at the end of Day 1: fewer than about 5 plausible candidates in 20 servers means stop and discuss.
- Cut: TypeScript, auto-fixes, UI, SARIF, a gateway, live servers.

## Safety and disclosure

- No deployed third-party service is contacted. Third-party server code never runs on the host. It runs only in a container with no network and no secrets.
- Named findings, the server list and the labelling items stay in `private/`, which git ignores, until maintainers have been told. The repository records only the SHA-256 of the server list, so the sample can be checked later without naming anyone now.
- Public CI runs the fixtures only.

## Prior art and the claim

- arXiv 2609.14780, "The Stochastic Deputy", treats the tenant ID as a tool parameter and removes it from the schema. It does not measure how common the pattern is.
- arXiv 2603.07473, "Caller Identity Confusion in MCP", was a large study of servers that do not authenticate the caller. It was withdrawn over experimental flaws and unresolved ethics in data collection. This project therefore uses public source and local replay only.
- The `Bartekszp/conjur-mcp-server` README reports agents setting `confirm: true` on the first call. The `ni-c/mcp-approval` README says a two-call token does not stop a model that was talked into the action.

I found no measurement of how often MCP tools accept model-asserted approval or identity (search done 22 December 2026).
