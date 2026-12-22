"""Run extract and flow over a split and report.

    python -m audit.run dev      # private/dev.json and private/dev.md (named), results/dev.json (counts only)
"""
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from audit.collect import PRIVATE
from audit.extract import Repo, summary
from audit.flow import analyse, verdict


def audit(row: dict) -> dict:
    repo = Repo.from_zip(PRIVATE / "src" / row["zip"])
    tools = repo.tools()
    out = []
    for t in tools:
        rows = analyse(repo, t)
        out.append({"tool": t.name, "file": t.file, "line": t.line, "form": t.form, "params": [p.name for p in t.params],
                    "opaque": [p.name for p in t.params if p.opaque], "notes": t.notes, "verdict": verdict(rows),
                    "name_match": any(r["by_name"] for r in rows), "authority": rows})
    return {"repo": row["repo"], "sha": row["sha"], "stars": row["stars"], "split": row["split"], "summary": summary(repo, tools),
            "failures": repo.failures, "tools": out}


def sample(split: str) -> list[dict]:
    return [r for r in json.loads((PRIVATE / "sample.json").read_text(encoding="utf-8")) if not r["skip"] and r["split"] == split]


def counts(servers: list[dict]) -> dict:
    tools = [t for s in servers for t in s["tools"]]
    params = [r for t in tools for r in t["authority"]]
    failures = Counter()
    for s in servers:
        failures.update(s["summary"]["failures"])
    return {
        "servers": len(servers), "servers_without_extracted_tools": sum(not s["tools"] for s in servers),
        "files": sum(s["summary"]["files"] for s in servers), "tools": len(tools), "tool_forms": dict(Counter(t["form"] for t in tools)),
        "params": sum(len(t["params"]) for t in tools), "tools_with_opaque_params": sum(bool(t["opaque"]) for t in tools),
        "tools_without_handler": sum("handler not found" in t["notes"] for t in tools), "extraction_failures": dict(failures.most_common()),
        "tools_with_name_match": sum(t["name_match"] for t in tools), "tool_verdicts": dict(Counter(t["verdict"] for t in tools)),
        "servers_with_flagged_tool": sum(any(t["verdict"] == "flagged" for t in s["tools"]) for s in servers),
        "servers_with_ambiguous_only": sum(any(t["verdict"] == "ambiguous" for t in s["tools"]) and not any(t["verdict"] == "flagged" for t in s["tools"]) for s in servers),
        "params_by_class_and_status": dict(sorted(Counter(f"{r['class']} {r['status']}" for r in params).items())),
    }


def main(split: str):
    with ProcessPoolExecutor(4) as pool:
        servers = list(pool.map(audit, sample(split)))
    (PRIVATE / f"{split}.json").write_text(json.dumps(servers, indent=1), encoding="utf-8")
    lines = ["| server | tools | name match | flagged | ambiguous | failures |", "|---|---|---|---|---|---|"]
    detail = []
    for s in servers:
        v = Counter(t["verdict"] for t in s["tools"])
        lines.append(f"| {s['repo']} | {len(s['tools'])} | {sum(t['name_match'] for t in s['tools'])} | {v['flagged']} | {v['ambiguous']} | {len(s['failures'])} |")
        detail += [f"- {s['repo']} `{t['tool']}` {r['param']}: {r['class']} {r['status']}, {'; '.join(r['why'][:2])}"
                   for t in s["tools"] for r in t["authority"] if r["status"] in ("gate", "attribution")]
    (PRIVATE / f"{split}.md").write_text("\n".join([*lines, "", *detail]) + "\n", encoding="utf-8")
    total = counts(servers)
    results = PRIVATE.parent / "results"
    results.mkdir(exist_ok=True)
    (results / f"{split}.json").write_text(json.dumps(total, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(total, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
