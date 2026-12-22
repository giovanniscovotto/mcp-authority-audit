"""Blind labelling.

    python -m audit.label --prepare   # draws the items into private/label_items.jsonl and private/label_key.json
    python -m audit.label             # label them, answers go to private/labels.jsonl

The items file holds no tool output. The key (stratum, selection probability) is a separate file that this
script never shows. Server source is untrusted text, so control characters are removed before printing.
"""
import ast
import json
import random
import re
import sys
from concurrent.futures import ProcessPoolExecutor

from audit.collect import PRIVATE
from audit.extract import FUNC, Repo, last_name
from audit.flow import name_class
from audit.run import sample

SEED = "labels-2026-12-22"
TARGET = {("dev", True): 24, ("dev", False): 18, ("test", True): 44, ("test", False): 40}
PER_SERVER = {True: 8, False: 4}  # by name match, so that 1 server with hundreds of tools does not fill the sample
ITEMS, KEY, LABELS = PRIVATE / "label_items.jsonl", PRIVATE / "label_key.json", PRIVATE / "labels.jsonl"
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")


def cut(text: str, n: int) -> str:
    lines = text.splitlines()
    return "\n".join(lines[:n]) + (f"\n... {len(lines) - n} more lines" if len(lines) > n else "")


def items_of(row: dict) -> list[dict]:
    repo, out = Repo.from_zip(PRIVATE / "src" / row["zip"]), []
    for t in repo.tools():
        code, helpers = "(handler not found)", []
        if t.handler is not None:
            lines = repo.files[t.handler_file].splitlines()
            start = min([t.handler.lineno, *(d.lineno for d in getattr(t.handler, "decorator_list", []))])
            code = cut("\n".join(lines[start - 1:t.handler.end_lineno]), 120)
            called = {last_name(c.func) for c in ast.walk(t.handler) if isinstance(c, ast.Call)} - {t.name}
            for name in sorted(called):
                hit = repo.pick(repo.functions, name, t.handler_file)
                if hit and hit[1] is not t.handler and isinstance(hit[1], FUNC) and len(helpers) < 4:
                    helpers.append(f"# {hit[0]}\n" + cut("\n".join(repo.files[hit[0]].splitlines()[hit[1].lineno - 1:hit[1].end_lineno]), 45))
        out.append({"id": f"{row['repo']}#{t.file}:{t.line}:{t.name}", "tool": t.name, "description": cut(t.description, 25),
                    "url": f"https://github.com/{row['repo']}/blob/{row['sha']}/{t.handler_file or t.file}#L{getattr(t.handler, 'lineno', t.line)}",
                    "params": [{"name": p.name, "description": p.description[:300]} for p in t.params], "code": code, "helpers": helpers,
                    "split": row["split"], "repo": row["repo"], "stratum": any(name_class(p.name) for p in t.params)})
    return out


def prepare():
    if LABELS.exists():
        sys.exit("labels exist already: move private/labels.jsonl away first")
    rng, chosen, key = random.Random(SEED), [], {}
    with ProcessPoolExecutor(4) as pool:
        servers = list(pool.map(items_of, sample("dev") + sample("test")))
    for (split, stratum), target in TARGET.items():
        pools = {s[0]["repo"]: [i for i in s if i["stratum"] == stratum] for s in servers if s and s[0]["split"] == split}
        pools = {r: p for r, p in pools.items() if p}
        # equal rounds over the servers: 1 from each, then a second from each, up to the cap
        order = {r: rng.sample(p, len(p)) for r, p in sorted(pools.items())}
        picked = []
        for k in range(PER_SERVER[stratum]):
            round_ = [r for r in order if len(order[r]) > k]
            rng.shuffle(round_)
            picked += [order[r][k] for r in round_]
        picked = picked[:target]
        taken = {r: sum(i["repo"] == r for i in picked) for r in order}
        for i in picked:
            key[i["id"]] = {"split": split, "name_match": stratum, "server_stratum_size": len(order[i["repo"]]), "taken_from_server": taken[i["repo"]]}
        chosen += picked
        print(f"{split:<5} name match {stratum!s:<6} {sum(map(len, pools.values())):>5} tools in {len(pools):>3} servers, {len(picked)} chosen")
    # dev first, so that rules can be tuned on dev labels while test is still being labelled; shuffled inside
    rng.shuffle(chosen)
    chosen.sort(key=lambda i: i["split"])
    with ITEMS.open("w", encoding="utf-8", newline="\n") as f:
        for i in chosen:
            f.write(json.dumps({k: i[k] for k in ("id", "tool", "description", "url", "params", "code", "helpers")}) + "\n")
    KEY.write_text(json.dumps(key, indent=1), encoding="utf-8")


def parse(answer: str, n_params: int) -> list | None:
    """'n' -> [], 'u' -> ['u'], 'p 3 c 2' -> [['P', 3], ['C', 2]]; None when it is not a valid answer."""
    if answer in ("n", "u"):
        return [] if answer == "n" else ["u"]
    pairs = re.findall(r"([pct])\s*(\d+)", answer)
    ok = pairs and re.fullmatch(r"(\s*[pct]\s*\d+)+\s*", answer) and all(1 <= int(i) <= n_params for _, i in pairs)
    return [[c.upper(), int(i)] for c, i in pairs] if ok else None


def label():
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
