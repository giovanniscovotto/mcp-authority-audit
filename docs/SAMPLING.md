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
