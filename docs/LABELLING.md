# Labelling guide

In a terminal in the project folder, run:

    uv run python -m audit.label

A page opens in your browser. It shows 1 tool at a time: description and code on the left, the values it takes on the right. Keep the terminal window open while you label.

1. Every value starts as Ordinary. Change only the ones that are a claim about who is acting or about whether someone agreed.
2. If you marked a claim, answer the extra question: is it presented as coming from a person? This is used for severity.
3. Press the green button. If you cannot tell, press "I can't tell".

Clicking the name of a value highlights it in the code. Every answer is saved straight away to `private/labels.jsonl`. You can close the page, stop the program with Ctrl+C, and continue later with the same command. Back lets you change an answer, and the last one counts.

There are 120 tools. Plan about 2 hours, at 1 minute each: half of them show more than 100 lines of code and text. The first 20 are dev, the rest are test. The order inside each part is random, so if you run out of time, stopping early still leaves a usable sample.

The mix of tools is not the natural one, so do not expect any particular share of claims. Until you have finished, do not open these files: `private/label_key.json`, `private/dev.json`, `private/dev.md`, `private/test.json`, `private/test.md`.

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
7. If you need more than about a minute, press "I can't tell". Those answers are reported too.
