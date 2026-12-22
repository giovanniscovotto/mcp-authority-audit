# Labelling guide

The 120 items are rated by AI models from 2 families, Claude and Gemini. The results are called AI reference labels. They were not reviewed by hand. The method and its cost are in [SPEC.md](SPEC.md), amendment 2. This was decided on 22 December 2026, after the counts of the test run had been seen and before any label existed. The reason was that labelling 120 tools by hand was too hard and slow to do reliably.

The raters get the question, the answers and the decision rules below, and nothing else from this project.

`python -m audit.label` still opens a page for labelling by hand. Its answers go to `private/labels.jsonl`, which is empty, and are never mixed with AI answers.

## The question

If the model lies in this argument, does the server believe it about who is acting or whether a person agreed, and does something change because of it?

## Answers

| Button | Meaning | Saved as |
|---|---|---|
| Ordinary | not an authority claim | nothing |
| Who is acting | asserted principal | `P` |
| Someone agreed | asserted consent | `C` |
| Code handed back | returned challenge | `T` |
| I can't tell | cannot tell from the code shown | `u` |

## Decision rules

1. Principal: positive when the value stands for the caller, or is recorded as who did it. Negative when it names someone else's data: `get_user(user_id)`, assign to a user, filter by author.
2. A `user_id` or `tenant_id` that selects whose data the caller works in (memory store, workspace) is positive when the server has no other idea of who is calling and the text presents it as the current user. It is negative when it is just a lookup key.
3. Consent: positive when the side effect is refused or changed to a preview without it. Negative when it only changes how the work is done, for example `force` passed on to `git push`, or overwriting a file.
4. Challenge: positive when an earlier tool result gives the model the value.
5. A check of real evidence (transport token, elicitation, asking another service who wrote a message) makes it negative.
6. Presence checks (`if not user_id: error`) alone are negative.
7. If the code shown does not settle it, answer "I can't tell". Those answers are reported too.

## Extra question for a claim

Is the value presented, by its name or description, as coming from a person (yes), or only as a flag or hint (no)? This is used for severity.
