# Sampling rule

Written and committed on 22 December 2026, before any repository in the frame was listed or opened. At that point only total counts had been queried: 19,542 Python repositories carry the topic `mcp-server`, and 2,361 of those have at least 10 stars.

## Frame

GitHub repository search:

    topic:mcp-server language:Python stars:>=10 fork:false archived:false pushed:>=2025-12-22

Search returns at most 1,000 results per query, so the frame is read in star ranges. The date on which it was read and the number of repositories are recorded.

- At least 10 stars: leaves out most coursework and one-off demos.
- Pushed in the last 12 months: someone is there to receive a report.

## Order

Repositories are sorted by the SHA-256 of `mcp-authority-audit-2026-12-22:<owner>/<name>`, name in lower case. This is a fixed random order that anyone can recompute.

## Eligibility

Walk the order and take a repository when all of these hold. Record the reason for each one skipped.

1. The owner has no repository in the sample yet.
2. The repository is at most 200 MB by the GitHub `size` field.
3. At least 1 Python file outside the excluded paths imports `mcp` or `fastmcp`.
4. At least 1 Python file outside the excluded paths contains `.tool`, `add_tool`, `list_tools`, `inputSchema` or `input_schema`.

Rules 3 and 4 are text searches and do not use the extractor. A repository that passes them but gives 0 extracted tools stays in the sample and counts as an extraction failure.

Excluded paths: any folder named test, tests, testing, example, examples, doc, docs, demo, demos, benchmark, benchmarks, venv, .venv, site-packages, node_modules, vendor or third_party, and files named `test_*.py`, `*_test.py` or `conftest.py`.

## Size and split

Stop at 50 repositories. The first 20 are dev, the next 30 are test. Each is pinned to the head commit of its default branch at collection time. 1 repository counts as 1 server.

## Limits

The result describes Python servers on GitHub with this topic and at least 10 stars. It says nothing about TypeScript servers, closed servers or how often each server is used.

## Result

Collected on 22 December 2026. The frame had 2,049 repositories. 71 were walked to reach 50: 20 had no import of `mcp` or `fastmcp` outside the excluded paths, and 1 was larger than 200 MB. SHA-256 of `private/sample.json`: `10b889d39040fde43cddfaf0bb09163e093d18b267633b107102a1967397d009`.

## Changes after the first look

All made on 22 December 2026 from reading dev servers only, before any label existed.

- Files under a top-level `build/` folder are ignored at extraction. 1 dev server ships a built copy of its own source there, which counted its tools twice. The sample itself did not change.
- `decision_maker` and `submitter` were added to the parameter-name regex, and `due_by`, `scheduled_by` and `expires_by` were removed from it. So the regex baseline was tuned on dev too, and only its test result is a fair estimate.
- The extractor was fixed for 5 patterns found on dev servers: a byte order mark, repository-local decorators, loops over functions, unpacked properties and a handler stored next to the schema. For test servers only counts were looked at: tools, name matches and failure reasons. 6 of the 30 test servers gave 0 tools. They were not opened.

## Amendment 1: 200 servers

Written and committed on 22 December 2026, before any repository beyond the first 50 was selected or downloaded.

Reason: the first 20 dev servers had 418 extracted tools. Static flow flagged 16 tools in 6 servers. On reading the code, 3 tools in 2 servers were clear cases (2 of the 3 are copies of 1 tool) and 9 tools in 2 servers were weak ones. That is below the checkpoint of about 5 set in the spec. 3 of 20 servers with a clear or weak case has a 95% Wilson interval of 5% to 36%, too wide to answer the question.

What changes:

- The sample grows from 50 to 200. The frame, the order and the eligibility rules stay the same: the walk continues where it stopped, with the frame read on 22 December. The first 50 keep their pinned commits.
- All of the first 50 are now dev. The next 150 are test.
- The 30 servers that were test moved to dev after some of their counts had been seen: 1,520 tools, 241 tools with a matching parameter name in 9 servers, 6 servers with 0 extracted tools, and the reasons for extraction failures. Flow was never run on them and no names were looked at. They moved because the extractor needs fixing on servers it fails on, and a server used for fixing cannot also be a fair test.
- Extractor, regex and flow are fixed using the 50 dev servers only, then frozen in a commit named in the section on the freeze. Until that commit, nothing except collection and the file comparison below runs on the 150 test servers.

This is a change of plan after looking at data. It is a decision about sample size and split, taken from dev counts, and no result from the new test servers existed when it was made.

### Copies

GitHub forks are already outside the frame. Copies that are not marked as forks are handled like this, by rules fixed before the new servers were collected:

- Copied repository: at least 50% of its Python files of 500 bytes or more are identical to files in 1 repository earlier in the sample. It stays in the sample and is marked.
- Copied tool, same repository: the same name (ignoring case, `-` and `_`) and at least half of all parameter names shared (Jaccard index 0.5 or more, 2 tools without parameters count as shared).
- Copied tool, different repositories: the same name, the same parameter names and an identical syntax tree of the handling code.

The first tool of each group, in sample order, stands for the group. Prevalence is reported twice: over all servers and tools, and without copied repositories and copied tools. Labelling items are drawn from the first tool of each group, and a copy inherits its label.

### Result of the amendment

The walk reached 200 servers after 278 repositories. Skipped: 65 had no import of `mcp` or `fastmcp` outside the excluded paths, 9 were larger than 200 MB, 3 had an owner already in the sample, and 1 had no tool registration text. No repository was a copy of an earlier one. The first 50 are the same repositories at the same commits. SHA-256 of `private/sample.json`: `f74029a14eb5fb16295d0e7937d0578d98bed8d42ebd9065acad8c92f36e0d95`.

### Freeze

The commit tagged `freeze-1` holds the extractor, the parameter-name regex, the flow rules, the copy rules and the labelling design. It was made before any of them ran on the 150 test servers. They were tuned on the 50 dev servers only. On dev, 47 of 50 servers have at least 1 extracted tool. The other 3 were read: 1 generates its tools at run time, 1 builds its list from data, and 1 holds only an MCP client.
If a crash has to be fixed after the freeze, the fix and its effect on dev are listed here.

### First run on test

Run once on 22 December 2026 with the frozen tools. Only counts were read. They are in `results/test.json`.

- 26 of 150 servers gave 0 extracted tools. 23 of the 26 have a recorded failure. These servers stay in the denominator as not analysed, and prevalence is reported for all 150 and for the 124 with tools.
- 1,249 functions carry a custom decorator that could not be resolved. 3 servers hold 1,131 of them. They look like tools and are not in the 5,333 extracted ones. The extractor was not changed for them, because that would tune it on test.

Labelling items drawn before any label existed: 20 dev and 100 test items from 64 servers. SHA-256 of `private/label_items.jsonl`: `36bbcec4861f89ab1e9ad39c19395a91d4ff30c0245863b591a1b4478473e291`. SHA-256 of `private/label_key.json`: `4799c105a6e3d34f8a4656f11d8d240e0f5ec65d347c13821ad39aca80a4a620`.
After the freeze, 1 line was added to the labelling script so that a console which cannot show a character does not stop it.

AI ratings, Gemini run 1: rated once on 22 December 2026 with `gemini-helium-high`, 10 batches, 120 of 120 answers valid, no failure and no tool event. Only validity was read. It took the weekly allowance from 86% to 26%, more than amendment 3 expected. SHA-256 of the 10 raw outputs, joined in name order: `d6dc1caafe8b9b36b300ac8c5d3d7d74ce9effa01bc82e5f13d719b95dc96a62`.

AI ratings, Opus runs 1 to 3: rated on 22 December 2026 with `claude-opus-5-6`, 30 batches and 1 retry. 359 of 360 answers were valid at the first attempt. 1 cited a line that does not exist and was valid at the retry. No agent opened anything but its own file. SHA-256 of the 31 raw outputs, joined in name order: `4906305654703282f9eb641c44800d490c87e5a0a4d3291e1388b9cccbe86a48`. The results are in [RESULTS.md](RESULTS.md).
