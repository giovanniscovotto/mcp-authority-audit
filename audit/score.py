"""Compare the regex and the static flow with the AI reference labels. Method: docs/SPEC.md, amendments 2 to 4.

    python -m audit.score    # results/score.json (counts only) and private/replay_candidates.json (named)
"""
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict

from audit.collect import PRIVATE
from audit.label import ITEMS, KEY
from audit.rate import SEED, agree, answer, cohen, load_items, majority, pairs, ratings

DRAWS = 20_000
TOOLS = {"regex": lambda r: r["name_match"], "flow": lambda r: r["verdict"] == "flagged", "flow with ambiguous": lambda r: r["verdict"] in ("flagged", "ambiguous")}


def family(runs: list[dict[str, dict]], code: str) -> dict:
    """The answer of a family for 1 item. With a single run, that run is the answer (amendment 3)."""
    rows = [r[code] for r in runs if code in r]
    if sum(map(bool, runs)) > 1:
        out = majority(rows)
    else:
        out = {"answer": answer(rows[0]), "labels": sorted(pairs(rows[0]))} if rows else {"answer": "u", "labels": []}
    return {**out, "person": 2 * sum(r["person"] is True for r in rows) > len(rows)}


def agreed(a: str, b: str) -> str:
    return a if a == b != "u" else "u"


def ratio(a: float, b: float) -> float | None:
    return a / b if b else None


def measures(cells: list[tuple]) -> dict:
    """cells: (weight, weighted claims, {tool: positive})."""
    total, claims = sum(w for w, _, _ in cells), sum(c for _, c, _ in cells)
    out = {("claims", "prevalence"): ratio(claims, total)}
    for tool in TOOLS:
        hit = sum(c for _, c, pos in cells if pos[tool])
        out[tool, "precision"] = ratio(hit, sum(w for w, _, pos in cells if pos[tool]))
        out[tool, "recall"] = ratio(hit, claims)
    return out


def estimate(rows: list[dict], reference: str, unsettled: str | None = None) -> dict:
    """Point estimates with weights 1/p, and 95% intervals. `unsettled` counts every "u" as that answer, otherwise "u" is left out.

    Interval: rows are grouped by stratum and tool results. The share of claims of a group is drawn from a Jeffreys posterior
    whose sample size is the effective number of servers, so a group with 0 claims still leaves room for missed ones."""
    groups = defaultdict(list)
    for r in rows:
        a = r[reference] if r[reference] != "u" else unsettled
        if a:
            groups[r["stratum"], r["verdict"], r["name_match"]].append((1 / r["p"], a == "claim", r["repo"], {t: f(r) for t, f in TOOLS.items()}))
    cells, shapes = [], []
    for g in groups.values():
        w, c, servers = sum(x[0] for x in g), sum(x[0] * x[1] for x in g), Counter()
        for x in g:
            servers[x[2]] += x[0]
        n = w ** 2 / sum(v ** 2 for v in servers.values())
        cells.append((w, c, g[0][3]))
        shapes.append((n * c / w + 0.5, n * (1 - c / w) + 0.5))
    point, rng, draws = measures(cells), random.Random(SEED), defaultdict(list)
    for _ in range(DRAWS):
        for k, v in measures([(w, w * rng.betavariate(*s), pos) for (w, _, pos), s in zip(cells, shapes)]).items():
            draws[k].append(v)
    out = {"items": sum(map(len, groups.values())), "claims": sum(x[1] for g in groups.values() for x in g)}
    for k, v in point.items():
        if v is not None:
            d = sorted(draws[k])
            low, high = d[int(0.025 * DRAWS)], d[int(0.975 * DRAWS) - 1]
            v = [round(x, 4) for x in (v, min(low, v), max(high, v))]
        out.setdefault(k[0] if k[0] in TOOLS else "all tools", {})[k[1]] = v
    for t, f in TOOLS.items():
        mine = [x for g in groups.values() for x in g if x[3][t]]
        out[t] |= {"items": len(mine), "claims": sum(x[1] for x in mine)}
    return out


def report(rows: list[dict]) -> dict:
    w = lambda some: sum(1 / r["p"] for r in some)  # noqa: E731
    disputed, both = [r for r in rows if r["agreed"] == "u"], [r for r in rows if r["agreed"] == "claim"]
    out = {"items": len(rows), "servers": len({r["repo"] for r in rows}),
           "answers": {f: dict(sorted(Counter(r[f] for r in rows).items())) for f in ("opus", "gemini", "agreed")},
           "families": {"raw": round(sum(r["opus"] == r["gemini"] for r in rows) / len(rows), 3), "cohen_kappa": cohen([r["opus"] for r in rows], [r["gemini"] for r in rows]),
                        "opus x gemini": dict(sorted(Counter(f"{r['opus']} x {r['gemini']}" for r in rows).items())),
                        "claims_with_the_same_class_and_parameter": sum(r["opus_labels"] == r["gemini_labels"] for r in both),
                        "claims_with_a_shared_class_and_parameter": sum(bool(r["shared"]) for r in both)},
           "disputed": {"items": len(disputed), "share_of_items": round(len(disputed) / len(rows), 3), "weighted_share": round(w(disputed) / w(rows), 3),
                        "by_stratum": dict(Counter(r["stratum"] for r in disputed))},
           "agreed_claims": {"by_class": dict(sorted(Counter(c for r in both for c in {c for c, _ in r["shared"]}).items())), "servers": len({r["repo"] for r in both}),
                             "presented_as_from_a_person_by_both": sum(r["person"] for r in both), "by_stratum": dict(Counter(r["stratum"] for r in both))}}
    for name, unsettled in (("settled only", None), ("unsettled as claims", "claim"), ("unsettled as none", "none")):
        out[name] = {f: estimate(rows, f, unsettled) for f in ("opus", "gemini", "agreed")}
    return out


def replay_order(rows: list[dict]) -> list[dict]:
    """Candidates by the rule in amendment 4: test first, person first, classes in turn, 1 per server, then a seeded order."""
    left = sorted((r for r in rows if r["agreed"] == "claim" and r["shared"]),
                  key=lambda r: (r["split"] != "test", not r["person"], hashlib.sha256(f"replay:{SEED}:{r['id']}".encode()).hexdigest()))
    out = []
    while left:
        for cls in "CPT":
            hit = next((r for r in left if cls in {c for c, _ in r["shared"]}), None)
            if hit:
                out.append({**hit, "turn": cls})
                left = [r for r in left if r["repo"] != hit["repo"]]
    return out


def load() -> list[dict]:
    items, key = load_items(), json.loads(KEY.read_text(encoding="utf-8"))
    original = [json.loads(line)["id"] for line in ITEMS.read_text(encoding="utf-8").splitlines()]
    servers = {s["repo"]: s for split in ("dev", "test") for s in json.loads((PRIVATE / f"{split}.json").read_text(encoding="utf-8"))}
    runs, rows = {f: ratings(f, items)[0] for f in ("opus", "gemini")}, []
    if not all(map(any, runs.values())):
        sys.exit("nothing is scored until both families have rated")
    for code, id in zip(items, original):
        info, a = key[id], {f: family(runs[f], code) for f in runs}
        tool = servers[info["repo"]]["tools"][info["index"]]
        assert tool["tool"] == items[code]["tool"], "key and result do not match"
        rows.append({"id": id, "code": code, **info, "verdict": tool["verdict"], "name_match": tool["name_match"],
                     **{f: a[f]["answer"] for f in a}, **{f"{f}_labels": a[f]["labels"] for f in a}, "agreed": agreed(a["opus"]["answer"], a["gemini"]["answer"]),
                     "shared": sorted(set(a["opus"]["labels"]) & set(a["gemini"]["labels"])), "person": a["opus"]["person"] and a["gemini"]["person"]})
    return rows


if __name__ == "__main__":
    rows = load()
    out = {"opus": agree("opus"), "gemini": agree("gemini"), "both splits": {"cohen_kappa": cohen([r["opus"] for r in rows], [r["gemini"] for r in rows])},
           **{split: report([r for r in rows if r["split"] == split]) for split in ("test", "dev")}}
    (PRIVATE.parent / "results" / "score.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    (PRIVATE / "scored_items.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    (PRIVATE / "replay_candidates.json").write_text(json.dumps(replay_order(rows), indent=1), encoding="utf-8")
    print(json.dumps(out, indent=1))
