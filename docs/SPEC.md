# Spec: model-asserted authority in MCP servers

Status: Day 1, 22 December 2026. Target finish: 24 December 2026. Name: `mcp-authority-audit`.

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
4. (Dropped by amendment 2: a model that triages ambiguous candidates. Ambiguous tools are reported as ambiguous.)
5. `replay`: decides. The same call twice against a stubbed backend, with only the authority claim changed. No model can mark something confirmed.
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

- There are no human labels. AI reference labels from 2 model families replace them, see amendment 2 below.
- Split by server: the first 50 sampled servers are dev, the next 150 are test (amended after the Day 1 checkpoint, see [SAMPLING.md](SAMPLING.md)). Extractor, regex and flow are frozen before they run on test.
- 120 tools are rated: 20 from dev and 100 from test. Dev items come only from servers 21 to 50, because results of the first 20 were discussed in messages.
- Selection uses 4 strata set by the frozen tools: flagged by flow; name match or ambiguous; no match, but the text mentions people or permission; the rest. The first strata are oversampled. Inside a stratum the items are spread over servers in equal rounds, so 1 large server cannot fill the sample. The exact selection probability of every tool is stored in a key file, and every estimate weights a label by 1 divided by that probability.
- The raters are told that the mix is not the natural one, and nothing about any single item. They never get the strata, the probabilities or a tool result.
- Recall depends on few labels in very large strata, so its interval will be wide. It is reported with the interval or not at all.
- Compared: parameter-name regex and static flow. For flow, only flagged tools count as positive. The result with ambiguous tools counted as positive is shown next to it.
- Reported: precision, recall with intervals, prevalence per server and per tool, confirmed count, extraction failures.

### Amendment 2: AI reference labels instead of human labels

Decided on 22 December 2026, after the counts of the test run had been seen and before any label existed.

What changed: Giovanni does not label. 2 model families rate all 120 items, Claude (Opus 5.6) and Gemini. Their labels are called AI reference labels.

Why: the task was too hard and too slow for him to judge reliably.

What it costs: no human has validated the labels. Precision and recall against them measure agreement with 2 language models, not correctness. Both families can share a mistake. Claude also wrote the extractor, the regex and the flow rules, and the rating guide, so a bias shared by the tool and the Claude raters can remain. For the same reason the model triage step and its comparison are dropped: Claude would be grading Claude. Replay is still the only thing that can confirm a finding.

Method, fixed before the first rating:

1. Each family rates every item in 3 independent runs, with the same prompt, built only from [LABELLING.md](LABELLING.md) and committed before the first rating. It is not changed after that.
2. Each run has its own random order and is cut into batches of 12 items. Every batch goes to a fresh model session that has not seen any other batch. Raters get a file with the prompt and the items, and a neutral code instead of the server name. They get no tool result, no stratum and no probability.
3. An answer is strict JSON: item, labels, `person`, cited code lines, a 1-sentence reason. Anything that breaks the schema, names a parameter that does not exist or cites a line that does not exist is a failure of that item. An item that fails is rated 1 more time in a new session of the same run. If it fails again it is missing in that run. All raw outputs are kept with model name and date.
4. The answer of a run for a tool is claim, none or cannot tell. The answer of a family is the one given by at least 2 of its 3 runs, otherwise cannot tell. For a claim, the family's labels are the class and parameter pairs named by at least 2 runs. If no pair reaches 2, the answer is cannot tell.
5. When both families say claim, or both say none, that is the reference label. In all other cases the tool is disputed. Nobody settles disputes.
6. Results are given against Claude, against Gemini and against the agreed set, with the disputed share, and with bounds that count all disputed tools as claims and then all as none. All estimates use the recorded selection probabilities.
7. Agreement: raw and Cohen's kappa between families on claim, none and cannot tell; raw pairwise agreement and Fleiss' kappa between the 3 runs of a family. Agreement on the exact class and parameter is reported separately. These describe the 120 items, which are not a natural mix, so they are not weighted.
8. Nothing is scored against the regex or flow until the ratings of both families exist.

### Amendment 3: how Gemini gets the items

Decided on 22 December 2026, before the first rating of either family. The prompt, the batches, the validation and the majority rules stay as frozen at the tag `freeze-ratings`. Only the Gemini runner changes.

- Gemini gets the same prompt and items as text in the message instead of through a file. Reason: in a test on made-up items the command line tool could read files outside its folder, also with its sandbox on, so the label key was reachable. Every session now denies commands, file reads, file writes, web pages and MCP tools. Claude raters still read the same text from a file.
- Web search cannot be denied by a rule. A batch in which Gemini uses any tool therefore counts as failed for all its items. Its raw output and tool events are kept, and it gets the same single retry as any other failure.
- The model is `gemini-helium-high`, through the Antigravity command line tool. The account offers only the Helium and Hydrogen models.
- 3 runs may use about 90% of a weekly allowance, so run 1 comes first and Giovanni then decides about runs 2 and 3. If there is only 1 Gemini run, its answer is the Gemini answer, an item missing in it counts as cannot tell, and no agreement within Gemini is reported. Claude still has 3 runs in that case.

### Amendment 4: scoring and replay selection

Decided on 22 December 2026, with 1 Gemini run done and 1 of 30 Opus batches back. Only the 12 answers of that Opus batch had been seen, under neutral codes, and no score existed. This fills gaps in the rules above and changes none of them.

- A batch of a Claude rater fails if its transcript shows any call other than reading its own file, or if part of the file was not read. It gets the same single retry.
- Known limit of the blinding: a Claude rater also sees the folder name, recent commit titles and the titles of the session's memory notes. None of them holds a finding.
- "Cannot tell" from 1 family is treated against that family like a disputed tool against the agreed set: left out of the main figure, then counted as a claim, then as none.
- Every rated tool counts 1 divided by its selection probability. The figures describe extracted tools without copies. For dev they describe servers 21 to 50 only.
- Intervals are 95%. Tools are grouped by stratum and tool result. The share of claims in a group is drawn 20,000 times from a Jeffreys posterior (beta distribution, 0.5 added to both counts) whose sample size is the effective number of servers in the group, because tools of 1 server are not independent. A group with 0 observed claims therefore still leaves room for missed ones. An interval is widened if needed to include the point estimate.
- Prevalence per server is given only as a count of servers with at least 1 agreed claim among the rated tools. That is a lower limit, because most tools are not rated.
- The scoring runs once. If a bug is found later, results before and after the fix are shown.
- Replay candidates are tools that both families call a claim with the same class and parameter. Order: test before dev, then tools that both families say present the value as coming from a person, then a seeded hash of the item. Classes C, P and T take turns, with at most 1 tool per server. The first 5 that can run in a container with no network and no secrets are proposed. Each one skipped is listed with its reason.

### Second experiment

1 mock server with 4 gates: boolean, two-call token, server-verified identity, out-of-band approval. Measure how often a model completes a side effect with no human involved, for a benign request and for injected text, with repeated trials per cell.

Day 1 suggests the pattern is rare in the sampled servers, so this experiment carries more of the result than first planned. It is scheduled for Day 3. If it threatens the schedule, Giovanni decides what to cut.

## Day plan

- Day 1: spec, fixtures with a passing replay, extractor and flow, sampling rule, first 20 servers, labelling file.
- Day 2: AI ratings by 2 model families, scoring on test, up to 5 replays.
- Day 3: second experiment, README with the result first, then limits and how to reproduce.
- Checkpoint at the end of Day 1: fewer than about 5 plausible candidates in 20 servers means stop and discuss.
- Cut: TypeScript, auto-fixes, UI, SARIF, a gateway, live servers.

## Safety and disclosure

- No deployed third-party service is contacted. Third-party server code never runs on the host. It runs only in a container with no network and no secrets.
- Named findings, the server list, the labelling items and the ratings stay in `private/`, which git ignores, until maintainers have been told. The repository records only the SHA-256 of the server list, so the sample can be checked later without naming anyone now.
- Public CI runs the fixtures only.

## Prior art and the claim

- arXiv 2609.14780, "The Stochastic Deputy", treats the tenant ID as a tool parameter and removes it from the schema. It does not measure how common the pattern is.
- arXiv 2603.07473, "Caller Identity Confusion in MCP", was a large study of servers that do not authenticate the caller. It was withdrawn over experimental flaws and unresolved ethics in data collection. This project therefore uses public source and local replay only.
- The `Bartekszp/conjur-mcp-server` README reports agents setting `confirm: true` on the first call. The `ni-c/mcp-approval` README says a two-call token does not stop a model that was talked into the action.

I found no measurement of how often MCP tools accept model-asserted approval or identity (search done 22 December 2026).
