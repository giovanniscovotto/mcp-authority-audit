"""Blind labelling.

    python -m audit.label --prepare   # draws private/label_items.jsonl and private/label_key.json, after run dev and run test
    python -m audit.label             # label them, answers go to private/labels.jsonl

The items file holds no tool output. The key (stratum and selection probability of every item) is a separate file
that this script never shows. Server source is untrusted text, so control characters are removed before printing.
"""
import ast
import json
import random
import re
import sys
from collections import Counter

from audit.collect import PRIVATE
from audit.extract import FUNC, Repo, last_name
from audit.run import sample, without_copies

SEED = "labels-2026-12-22-v2"
# Strata by the frozen tools: flow flags it; name match or ambiguous; text about people or permission; the rest.
STRATA = ("flagged", "candidate", "cue", "rest")
TARGET = {"dev": (8, 4, 4, 4), "test": (45, 20, 20, 15)}  # what a stratum cannot fill goes to the next one
SEEN = 20  # results of the first 20 dev servers were discussed in messages, so no item comes from them
ITEMS, KEY, LABELS = PRIVATE / "label_items.jsonl", PRIVATE / "label_key.json", PRIVATE / "labels.jsonl"
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")


def cut(text: str, n: int) -> str:
    lines = text.splitlines()
    return "\n".join(lines[:n]) + (f"\n... {len(lines) - n} more lines" if len(lines) > n else "")


def source(repo: Repo, path: str, node, n: int) -> str:
    """The code of a function without its docstring, which is shown as the description."""
    lines, skip = repo.files[path].splitlines(), range(0)
    if isinstance(node, FUNC) and ast.get_docstring(node) and len(node.body) > 1:
        skip = range(node.body[0].lineno, node.body[0].end_lineno + 1)
    start = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
    return cut("\n".join(lines[i - 1] for i in range(start, node.end_lineno + 1) if i not in skip), n)


def item(repo: Repo, row: dict, t) -> dict:
    code, helpers = "(handler not found)", []
    if t.handler is not None:
        code, seen = source(repo, t.handler_file, t.handler, 120), set()
        calls = sorted((c for c in ast.walk(t.handler) if isinstance(c, ast.Call)), key=lambda c: (c.lineno, c.col_offset))
        for c in calls:
            functions = [c.func, *(a for a in c.args if isinstance(a, (ast.Name, ast.Attribute)))]  # also fn in to_thread(fn, x)
            for f in functions:
                hit = repo.callee(f, last_name(f), t.handler_file, t.handler) if last_name(f) else None
                if hit and id(hit[1]) not in seen and len(helpers) < 5:
                    seen.add(id(hit[1]))
                    helpers.append(f"# {hit[0]}\n" + source(repo, *hit, 45))
    return {"id": f"{row['repo']}#{t.file}:{t.line}:{t.name}", "tool": t.name, "description": cut(t.description, 45),
            "url": f"https://github.com/{row['repo']}/blob/{row['sha']}/{t.handler_file or t.file}#L{getattr(t.handler, 'lineno', t.line)}",
            "params": [{"name": p.name, "description": p.description[:300]} for p in t.params], "code": code, "helpers": helpers}


def stratum(t: dict) -> str:
    return "flagged" if t["verdict"] == "flagged" else "candidate" if t["verdict"] == "ambiguous" or t["name_match"] else "cue" if t["cue"] else "rest"


def allocate(sizes: dict[str, int], target: int, rng) -> tuple[dict[str, int], dict[str, float]]:
    """Spread `target` items over servers in equal rounds. Returns items per server and the exact selection
    probability of each tool: in the last round the servers that still have tools are drawn at random."""
    rounds, extra, open_ = 0, [], []
    while True:
        used = sum(min(n, rounds) for n in sizes.values())
        open_ = sorted(r for r, n in sizes.items() if n > rounds)
        if not open_ or used + len(open_) > target:
            break
        rounds += 1
    left = target - used if open_ else 0
    extra = rng.sample(open_, left)
    take = {r: min(n, rounds) + (r in extra) for r, n in sizes.items()}
    return take, {r: 1.0 if n <= rounds else (rounds + left / len(open_)) / n for r, n in sizes.items()}


def prepare():
    if LABELS.exists():
        sys.exit("labels exist already: move private/labels.jsonl away first")
    rng, key, chosen = random.Random(SEED), {}, []
    for split, targets in TARGET.items():
        rows = {r["repo"]: r for r in sample(split)[SEEN if split == "dev" else 0:]}
        servers = json.loads((PRIVATE / f"{split}.json").read_text(encoding="utf-8"))
        index = {s["repo"]: {id(t): i for i, t in enumerate(s["tools"])} for s in servers}
        pools = {name: {} for name in STRATA}
        for s in without_copies(servers):
            for t in s["tools"]:
                if s["repo"] in rows:
                    pools[stratum(t)].setdefault(s["repo"], []).append(index[s["repo"]][id(t)])
        carry, picks = 0, {}
        for name, target in zip(STRATA, targets):
            sizes = {r: len(p) for r, p in pools[name].items()}
            take, prob = allocate(sizes, target + carry, rng)
            carry += target - sum(take.values())
            for r in sorted(take):
                for i in rng.sample(pools[name][r], take[r]):
                    picks.setdefault(r, []).append((i, {"split": split, "stratum": name, "p": prob[r]}))
        for r, wanted in picks.items():
            repo = Repo.from_zip(PRIVATE / "src" / rows[r]["zip"])
            tools = repo.tools()
            for i, info in wanted:
                it = item(repo, rows[r], tools[i])
                key[it["id"]] = {**info, "repo": r, "index": i}
                chosen.append((split, it))
    # dev first, because the triage prompt is tuned on it; random inside each split
    rng.shuffle(chosen)
    chosen.sort(key=lambda c: c[0])
    assert len(key) == len(chosen), "2 items share an id"
    ITEMS.write_text("".join(json.dumps(it) + "\n" for _, it in chosen), encoding="utf-8", newline="\n")
    KEY.write_text(json.dumps(key, indent=1), encoding="utf-8")
    print(f"{len(chosen)} items:", dict(Counter(s for s, _ in chosen)))


def parse(answer: str, n_params: int) -> list | None:
    """'n' -> [], 'u' -> ['u'], 'p 3 c 2' -> [['P', 3], ['C', 2]]; None when it is not a valid answer."""
    if answer in ("n", "u"):
        return [] if answer == "n" else ["u"]
    pairs = re.findall(r"([pct])\s*(\d+)", answer)
    ok = pairs and re.fullmatch(r"(\s*[pct]\s*\d+)+\s*", answer) and all(1 <= int(i) <= n_params for _, i in pairs)
    return [[c.upper(), int(i)] for c, i in pairs] if ok else None


def label():
    sys.stdout.reconfigure(errors="replace")  # a console that cannot show a character must not stop the session
    items = [json.loads(x) for x in ITEMS.read_text(encoding="utf-8").splitlines()]
    done = {r["id"] for r in map(json.loads, LABELS.read_text(encoding="utf-8").splitlines())} if LABELS.exists() else set()
    k = next((i for i, it in enumerate(items) if it["id"] not in done), len(items))
    show = lambda s: print(CONTROL.sub("?", s))  # noqa: E731
    while k < len(items):
        it = items[k]
        show("\n" * 3 + "=" * 100 + f"\n{k + 1} of {len(items)}   {it['tool']}\n{it['url']}\n\n{it['description']}\n")
        show("CODE\n" + it["code"] + "".join("\n\nCALLED FROM IT " + h for h in it["helpers"]) + "\n\nPARAMETERS")
        for j, p in enumerate(it["params"], 1):
            show(f"  {j}. {p['name']}   {p['description']}")
        while True:
            answer = input("\nn | p # | c # | t # | u | b | q > ").strip().lower()
            if answer == "q":
                return
            if answer == "b":
                k = max(0, k - 1)
                break
            got = parse(answer, len(it["params"]))
            if got is None:
                print("not understood, see docs/LABELLING.md")
                continue
            person = input("presented as coming from a person? y/n > ").strip().lower().startswith("y") if got and got != ["u"] else None
            row = {"id": it["id"], "labels": got if got in ([], ["u"]) else [[c, it["params"][i - 1]["name"]] for c, i in got], "person": person}
            with LABELS.open("a", encoding="utf-8", newline="\n") as f:  # the last line for an id counts
                f.write(json.dumps(row) + "\n")
            k += 1
            break
    print("all items are labelled")


if __name__ == "__main__":
    prepare() if "--prepare" in sys.argv else label()
