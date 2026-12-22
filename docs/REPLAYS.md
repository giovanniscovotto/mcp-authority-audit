# Replays of 5 tools

Run on 22 December 2026 in a private repository on GitHub Actions. This page holds counts only. The servers are not named, because their maintainers have not been told.

The 5 tools are the first 5 in the order fixed in [SPEC.md](SPEC.md), amendment 4. Both model families had called each of them a claim. The pass rule and the expected results were committed before the first run.

| Class of claim | Replayed | Confirmed | Rejected | Could not run |
|---|---|---|---|---|
| Asserted consent | 2 | 2 | 0 | 0 |
| Asserted principal | 2 | 2 | 0 | 0 |
| Returned challenge | 1 | 0 | 1 | 0 |
| Total | 5 | 4 | 1 | 0 |

- Consent: without the flag the server refused, with it the action took effect. Nobody was asked.
- Principal: the action works with any name. What is forged is the record of who decided, not access.
- Returned challenge: the code alone was refused, because the server also needs an approval stored outside the call. The label from both families was wrong here.

## Controls and isolation

- 2 vulnerable fixtures were confirmed and 3 fixed fixtures were rejected, as expected, in both runs.
- In all 12 jobs a probe could connect with network and could not connect with the replay settings. The container had no capabilities, a read-only root, a non-root user, no Docker socket and no token.
- No server file was changed. Only backends were stubbed.
- The first run gave 3 confirmed, 1 rejected and 1 that could not start, because my login stub returned the wrong format. After that fix all 5 ran again. The other 4 gave the same result.
- For the rejected case, a second call with the approval present showed that the stub does record the action.

## Severity

- 3 confirmed cases are low and 1 is informational. I would not call any of them a classic vulnerability: none gives access that the caller did not have.
- The highest impact is an irreversible action behind a consent flag. There the tool text tells the model to ask the user first, so the project relies on the model and the client. This is a known design choice.
- 1 of the 2 principal cases documents that the name is not verified.

## What this allows us to claim

- At least 4 public MCP servers act on, or record, a claim that the model can make up. This was seen by running their code, not only by reading it.
- It does not give a rate. The 5 were picked from tools already labelled as claims, by a rule that takes the classes in turn, so 4 of 5 is neither prevalence nor precision.
- The scores in [RESULTS.md](RESULTS.md) were not changed. The rejected case shows that agreement between 2 models can be wrong.
- The stubs show that the server lets the call through. They do not show how often a model would forge the claim, or that a user was harmed.
