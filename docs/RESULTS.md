# Results against AI reference labels

Scored once on 22 December 2026 with the rules in [SPEC.md](SPEC.md), amendments 2 to 4. All numbers are in `results/score.json` unless marked otherwise. The labels come from 2 language models and were not reviewed by hand. 5 of the agreed claims were replayed later: 4 confirmed, 1 rejected, see [REPLAYS.md](REPLAYS.md).

## Test: 100 rated tools from 52 servers

Main figures use the 87 tools on which both model families agree. Weights are 1 divided by the selection probability. Brackets hold 95% intervals.

| | Precision | All disputed as none, as claims | Agreed claims among rated tools it marks |
|---|---|---|---|
| Parameter-name regex | 24% (14% to 49%) | 17%, 46% | 25 of 53 |
| Static flow | 60% (28% to 86%) | 45%, 69% | 23 of 37 |
| Static flow with ambiguous | 27% (15% to 51%) | 19%, 47% | 25 of 51 |

| Precision against 1 family | Claude | Gemini |
|---|---|---|
| Parameter-name regex | 23% (12% to 48%) | 29% (16% to 52%) |
| Static flow | 49% (17% to 81%) | 67% (29% to 92%) |

- Recall is not measured in a useful way. The point estimates are 94% for the regex and 70% for flow, but the intervals reach down to 4% and 3%. If the disputed tools are claims, flow drops to 32% and the regex to 76%.
- Prevalence per tool has the same problem: 1.2% of extracted tools, or 3.8% if all disputed tools are claims, with an interval up to 27%.
- 16 servers have at least 1 agreed claim among the rated tools. That is 11% of the 150 test servers and 13% of the 124 with extracted tools. It is a lower limit on what these labels would show, because most tools were not rated.
- The 26 agreed claims: 21 have an asserted consent, 5 an asserted principal, 1 a returned challenge (1 tool has 2). Both families say that 11 of them present the value as coming from a person.
- Flow marks 14 rated tools that both families call ordinary. A parameter named `force` is behind 7 of them (count from the private item file).

## Dev: 20 rated tools from 12 servers

Both families agree on all 20: 7 claims, 13 none. Precision is 76% for the regex and 89% for flow, from 12 and 8 tools. The tools were tuned on dev, so this is not evidence of how well they work.

## Agreement

- Between families, test: 93% raw, Cohen's kappa 0.86. Both splits: kappa 0.88. Of the 26 agreed claims, 25 also have the same set of classes and parameters.
- Inside Claude, 3 runs, 120 tools: 97% raw pairwise, Fleiss' kappa 0.94. 115 tools got the same answer in all runs, 111 also the same labels.
- Gemini rated once, so there is no agreement inside Gemini.
- Disputed on test: 13 of 100 tools, or 2.7% by weight. 8 were marked by flow. On 6 of the 13 both families say they cannot tell.

## What limits these numbers

- Agreement between 2 models is not correctness. Both may share a mistake. Claude also wrote the flow rules and the rating guide.
- Raters saw at most 120 lines of a tool and 45 lines of each function it calls. 54 of 120 items were cut, and 9 of the 13 disputed ones. This made some answers "cannot tell".
- The intervals are wide on purpose: tools of 1 server count as almost 1 observation, and a group with 0 claims still leaves room for missed ones. The rule adds half a claim to every group. In very large groups that pushes the range up, so the lower end of prevalence and the upper end of recall are only the point estimate. They are not real limits. The rule was not changed after scoring.
- The weights of the drawn tools do not add up to the known number of tools: 2,359 against 4,362 in the largest test group. This is chance from drawing few servers. Checked after scoring, outside the fixed rules: with weights scaled to the known sizes, test precision is 60% for flow and 21% for the regex, recall 63% and 93%, prevalence 1.1%.
- Only extracted tools are covered. 26 of 150 test servers gave none.
- 1 rated tool shows its repository name inside its own code.
- Found after scoring: a plugin of mine for writing minimal code added its instructions to all 31 Claude rater agents. They do not mention the study or the classes, but I cannot rule out an effect. The labels were not redone.

An independent script recomputed the test and dev point estimates from the raw replies and got the same values.
