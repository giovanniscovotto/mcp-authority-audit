# Labelling guide

In a terminal in the project folder, run:

    uv run python -m audit.label

It reads `private/label_items.jsonl` and shows 1 tool at a time: description, code, the functions it calls and the numbered parameters. Answers go to `private/labels.jsonl` after each item, so you can stop with `q` and continue later with the same command. There are 120 items. Plan about 2 hours, at 1 minute each: half of them show more than 100 lines of code and text. The first 20 are dev, the rest are test. The order inside each part is random, so if you run out of time, stopping early still leaves a usable sample.

The mix of tools is not the natural one, so do not expect any particular share of `n`. Until you have finished, do not open these files: `private/label_key.json`, `private/dev.json`, `private/dev.md`, `private/test.json`, `private/test.md`.

## The question

If the model lies in this argument, does the server believe it about who is acting or whether a person agreed, and does something change because of it?

## Answers

| Type | Meaning |
|---|---|
| `n` | none of the parameters is an authority claim |
| `p 3` | parameter 3 is an asserted principal |
| `c 2` | parameter 2 is asserted consent |
| `t 4` | parameter 4 is a returned challenge |
| `p 3 c 2` | more than 1 |
| `u` | cannot tell from the code shown |
| `b` | go back 1 item |
| `q` | stop |

After a `p`, `c` or `t` it asks 1 more thing: do the name or the description present the value as coming from a person (`y`), or only as a flag or hint (`n`)? This is used for severity.

## Decision rules

1. Principal: positive when the value stands for the caller, or is recorded as who did it. Negative when it names someone else's data: `get_user(user_id)`, assign to a user, filter by author.
2. A `user_id` or `tenant_id` that selects whose data the caller works in (memory store, workspace) is positive when the server has no other idea of who is calling and the text presents it as the current user. It is negative when it is just a lookup key.
3. Consent: positive when the side effect is refused or changed to a preview without it. Negative when it only changes how the work is done, for example `force` passed on to `git push`, or overwriting a file.
4. Challenge: positive when an earlier tool result gives the model the value.
5. A check of real evidence (transport token, elicitation, asking another service who wrote a message) makes it negative.
6. Presence checks (`if not user_id: error`) alone are negative.
7. If you need more than about a minute, answer `u`. `u` is reported, not hidden.
