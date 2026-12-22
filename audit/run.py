"""Run extract and flow over a split and report.

    python -m audit.run dev      # private/dev.json and private/dev.md (named), results/dev.json (counts only)

Every tool gets a `group`, the first tool it is a copy of by the rules in docs/SAMPLING.md, or itself.
"""
import ast
import hashlib
import json
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from audit.collect import PRIVATE
from audit.extract import Repo, summary
from audit.flow import CUE, analyse, verdict


def audit(row: dict) -> dict:
    repo = Repo.from_zip(PRIVATE / "src" / row["zip"])
    tools = repo.tools()
    out = []
    for t in tools:
        rows = analyse(repo, t)
        code = "\n".join(repo.files[t.handler_file].splitlines()[t.handler.lineno - 1:t.handler.end_lineno]) if t.handler else ""
        out.append({"tool": t.name, "file": t.file, "line": t.line, "form": t.form, "params": [p.name for p in t.params],
                    "opaque": [p.name for p in t.params if p.opaque], "notes": t.notes, "verdict": verdict(rows),
                    "name_match": any(r["by_name"] for r in rows), "authority": rows,
                    "cue": bool(CUE.search(" ".join([t.description, code, *(p.name + " " + p.description for p in t.params)]))),
                    "tree": hashlib.sha256(ast.dump(t.handler).encode()).hexdigest() if t.handler else None})
    return {"repo": row["repo"], "sha": row["sha"], "stars": row["stars"], "split": row["split"], "copy_of": row.get("copy_of"), "summary": summary(repo, tools),
            "failures": repo.failures, "tools": out}


def sample(split: str) -> list[dict]:
    return [r for r in json.loads((PRIVATE / "sample.json").read_text(encoding="utf-8")) if not r["skip"] and r["split"] == split]


def group_copies(servers: list[dict]) -> None:
    """Sets tool["group"] to "repo#index" of the first tool of its group."""
    across: dict[tuple, str] = {}
    for s in servers:
        firsts: dict[str, list] = {}
        for i, t in enumerate(s["tools"]):
            name, params = re.sub(r"[-_]", "", t["tool"].lower()), {p.lower() for p in t["params"]}
            t["group"] = f"{s['repo']}#{i}"
            same = next((g for other, g in firsts.get(name, []) if not params | other or len(params & other) * 2 >= len(params | other)), None)
            key = (name, tuple(sorted(params)), t["tree"])
            if same or t["tree"] and key in across:
                t["group"] = same or across[key]
            else:
                firsts.setdefault(name, []).append((params, t["group"]))
                across.setdefault(key, t["group"])


def without_copies(servers: list[dict]) -> list[dict]:
    return [{**s, "tools": [t for i, t in enumerate(s["tools"]) if t["group"] == f"{s['repo']}#{i}"]} for s in servers if not s["copy_of"]]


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
        servers = list(pool.map(audit, sample(split), chunksize=1))
    group_copies(servers)
    (PRIVATE / f"{split}.json").write_text(json.dumps(servers, indent=1), encoding="utf-8")
    lines = ["| server | tools | name match | flagged | ambiguous | failures |", "|---|---|---|---|---|---|"]
    detail = []
    for s in servers:
        v = Counter(t["verdict"] for t in s["tools"])
        lines.append(f"| {s['repo']} | {len(s['tools'])} | {sum(t['name_match'] for t in s['tools'])} | {v['flagged']} | {v['ambiguous']} | {len(s['failures'])} |")
        detail += [f"- {s['repo']} `{t['tool']}` {r['param']}: {r['class']} {r['status']}, {'; '.join(r['why'][:2])}"
                   for t in s["tools"] for r in t["authority"] if r["status"] in ("gate", "attribution")]
    (PRIVATE / f"{split}.md").write_text("\n".join([*lines, "", *detail]) + "\n", encoding="utf-8")
    total = {"all": counts(servers), "without_copies": counts(without_copies(servers))}
    results = PRIVATE.parent / "results"
    results.mkdir(exist_ok=True)
    (results / f"{split}.json").write_text(json.dumps(total, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(total["all"], indent=1))
    print("without copies:", {k: total["without_copies"][k] for k in ("servers", "tools", "tool_verdicts", "servers_with_flagged_tool")})


if __name__ == "__main__":
    main(sys.argv[1])
