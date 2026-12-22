"""AI reference labels: batch files for the raters, validation of their answers, agreement. Method: docs/SPEC.md, amendment 2.

    python -m audit.rate make opus <folder>       # batch files for 3 runs, each with its own random order
    python -m audit.rate collect opus <folder> <transcripts>   # raw replies of the subagents to private/ratings/opus
    python -m audit.rate gemini <folder> <model> <run>  # 1 run with the Antigravity CLI, amendment 3
    python -m audit.rate agree opus               # valid answers and agreement inside 1 family

Answers never go to private/labels.jsonl. Nothing here reads the label key or a tool result.
"""
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from itertools import combinations
from pathlib import Path

from audit.collect import PRIVATE
from audit.label import ITEMS, clean, valid

RUNS, BATCH, SEED = 3, 12, "ratings-2026-12-22"
PROMPT = Path(__file__).resolve().parent.parent / "docs" / "RATER_PROMPT.md"
RATINGS = PRIVATE / "ratings"
REQUEST = "Read the file {} completely and do what it says. Reply with only the JSON array it asks for."


def load_items() -> dict[str, dict]:
    """Items under a neutral code, without the server name, the link or their place in the item file."""
    out = {}
    for line in ITEMS.read_text(encoding="utf-8").splitlines():
        it = clean(json.loads(line))
        code = "i" + hashlib.sha256(f"{SEED}:{it['id']}".encode()).hexdigest()[:8]
        lines = it["code"].splitlines()
        for h in it["helpers"]:
            lines += ["", "CALLED FROM IT", *h.splitlines()]
        out[code] = {**it, "id": code, "lines": lines}
    return out


def show(it: dict) -> str:
    params = [f"- {p['name']}" + (f": {' '.join(p['description'].split())}" if p["description"] else "") for p in it["params"]] or ["(none)"]
    return "\n".join([f"===== ITEM {it['id']} =====", f"TOOL: {it['tool']}", "DESCRIPTION:", it["description"] or "(none)", "PARAMETERS:", *params,
                      "CODE:", *(f"L{n}| {x}" for n, x in enumerate(it["lines"], 1)), f"===== END OF {it['id']} ====="])


def batches(items: dict[str, dict], run: int, only: set[str] | None = None) -> list[list[str]]:
    order = sorted(items)
    random.Random(f"{SEED}:{run}").shuffle(order)
    order = [c for c in order if only is None or c in only]
    return [order[i:i + BATCH] for i in range(0, len(order), BATCH)]


def write_batch(path: Path, items: dict[str, dict], codes: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(PROMPT.read_text(encoding="utf-8") + "\n" + "\n\n".join(show(items[c]) for c in codes) + "\n", encoding="utf-8", newline="\n")


def valid_rating(row, item: dict) -> bool:
    if not isinstance(row, dict) or set(row) != {"id", "labels", "person", "lines", "reason"}:
        return False
    if not valid({k: row[k] for k in ("id", "labels", "person")}, {item["id"]: item}):
        return False
    lines, claim = row["lines"], row["labels"] not in ([], ["u"])
    return (isinstance(lines, list) and all(type(n) is int and 1 <= n <= len(item["lines"]) for n in lines) and (bool(lines) or not claim)
            and isinstance(row["reason"], str) and 0 < len(row["reason"].strip()) <= 300)


def read_reply(text: str, codes: list[str], items: dict[str, dict]) -> tuple[dict[str, dict], dict[str, str]]:
    """Valid answers by item, and the reason of failure for every other item of the batch."""
    try:
        rows = json.loads(text.strip())
    except ValueError:
        return {}, dict.fromkeys(codes, "reply is not JSON")
    if not isinstance(rows, list):
        return {}, dict.fromkeys(codes, "reply is not a list")
    good, bad = {}, {}
    for c in codes:
        mine = [r for r in rows if isinstance(r, dict) and r.get("id") == c]
        if len(mine) == 1 and valid_rating(mine[0], items[c]):
            good[c] = mine[0]
        else:
            bad[c] = "answer breaks the schema" if len(mine) == 1 else f"{len(mine)} answers"
    return good, bad


def ratings(family: str, items: dict[str, dict]) -> tuple[list[dict[str, dict]], list[dict[str, str]]]:
    """Per run: valid answers, then items still failing. The second attempt counts only for items that failed the first."""
    runs, failed = [], []
    for run in range(1, RUNS + 1):
        good, bad = {}, {}
        for path in sorted((RATINGS / family).glob(f"run{run}-*.json"), key=lambda p: ("retry" in p.name, p.name)):
            raw = json.loads(path.read_text(encoding="utf-8"))
            g, b = read_reply(raw["reply"], [c for c in raw["items"] if c not in good], items)
            good.update(g)
            bad = {**{k: v for k, v in bad.items() if k not in g}, **b}
        runs.append(good)
        failed.append(bad)
    return runs, failed


def answer(row: dict) -> str:
    return "none" if row["labels"] == [] else "u" if row["labels"] == ["u"] else "claim"


def pairs(row: dict) -> frozenset:
    return frozenset(map(tuple, row["labels"])) if answer(row) == "claim" else frozenset()


def majority(rows: list[dict]) -> dict:
    """The answer of a family for 1 item from its valid runs."""
    votes = Counter(map(answer, rows))
    best = next((a for a, n in votes.items() if n >= 2), "u")
    if best != "claim":
        return {"answer": best, "labels": []}
    named = Counter(p for r in rows for p in pairs(r))
    labels = sorted(p for p, n in named.items() if n >= 2)
    return {"answer": "claim" if labels else "u", "labels": labels}


def cohen(a: list, b: list) -> float | None:
    n, ca, cb = len(a), Counter(a), Counter(b)
    seen, chance = sum(x == y for x, y in zip(a, b)) / n, sum(ca[k] * cb[k] for k in ca) / n ** 2
    return None if chance == 1 else (seen - chance) / (1 - chance)


def fleiss(table: list[list]) -> float | None:
    """Rows are items, each with the same number of answers."""
    n, k, total = len(table), len(table[0]), Counter(x for row in table for x in row)
    seen = sum(sum(c * (c - 1) for c in Counter(row).values()) for row in table) / (n * k * (k - 1))
    chance = sum((c / (n * k)) ** 2 for c in total.values())
    return None if chance == 1 else (seen - chance) / (1 - chance)


def inside(runs: list[dict[str, dict]]) -> dict:
    """Agreement between the runs of 1 family, on the items that have a valid answer in every run."""
    codes = sorted(set.intersection(*(set(r) for r in runs)))
    table = [[answer(r[c]) for r in runs] for c in codes]
    exact = [[(answer(r[c]), pairs(r[c])) for r in runs] for c in codes]
    raw = lambda t: round(sum(a == b for row in t for a, b in combinations(row, 2)) / (len(t) * len(list(combinations(runs, 2)))), 3)  # noqa: E731
    return {"items_with_all_runs": len(codes), "raw_pairwise": raw(table), "fleiss_kappa": round(fleiss(table), 3) if fleiss(table) is not None else None,
            "same_in_all_runs": sum(len(set(row)) == 1 for row in table), "raw_pairwise_exact_labels": raw(exact),
            "same_labels_in_all_runs": sum(len(set(row)) == 1 for row in exact)}


def make(family: str, folder: Path) -> None:
    """All batches, or after a first pass only the items that failed, as run<r>-retry<nn>."""
    items = load_items()
    started = (RATINGS / family).exists()
    failed = ratings(family, items)[1] if started else [None] * RUNS
    for run in range(1, RUNS + 1):
        if any((RATINGS / family).glob(f"run{run}-retry*.json")):
            continue  # 1 retry only
        for n, codes in enumerate(batches(items, run, None if failed[run - 1] is None else set(failed[run - 1])), 1):
            name = f"run{run}-{'retry' if started else 'batch'}{n:02}"
            write_batch(folder / name / "items.txt", items, codes)
            print(name, len(codes), "items", (folder / name / "items.txt").stat().st_size // 1000, "kB")


def codes_in(path: Path) -> list[str]:
    return re.findall(r"^===== ITEM (i[0-9a-f]{8}) =====$", path.read_text(encoding="utf-8"), re.M)


def save(family: str, name: str, codes: list[str], reply: str, **info) -> None:
    (RATINGS / family).mkdir(parents=True, exist_ok=True)
    path = RATINGS / family / f"{name}.json"
    if path.exists():
        raise SystemExit(f"{path.name} exists already: raw outputs are never overwritten")
    path.write_text(json.dumps({"name": name, "items": codes, **info, "reply": reply}, indent=1, ensure_ascii=False), encoding="utf-8")


def collect(family: str, folder: Path, transcripts: Path) -> None:
    """Subagents: take the last reply of each transcript. An agent that made any call other than reading its own batch file,
    or did not see every line of it, is saved without a reply, which makes all items of the batch fail."""
    for path in sorted(transcripts.glob("*.output")) + sorted(transcripts.glob("*.jsonl")):
        rows = []
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
        messages = [r["message"] for r in rows if isinstance(r, dict) and isinstance(r.get("message"), dict)]
        parts = [p for m in messages if m.get("role") == "assistant" and isinstance(m.get("content"), list) for p in m["content"]]
        first = next((json.dumps(m["content"]) for m in messages if m.get("role") == "user"), "")
        hit = re.search(rf"{re.escape(folder.name)}[\\/]+(run\d-(?:batch|retry)\d\d)[\\/]+items\.txt", first)
        if not hit or (RATINGS / family / f"{hit[1]}.json").exists():
            continue
        batch = folder / hit[1] / "items.txt"
        calls = [p for p in parts if p.get("type") == "tool_use"]
        final = [c for c in calls if c["name"] == "SubagentHandback"]
        other = [c for c in calls if c not in final and not (c["name"] == "Read" and Path(c["input"].get("file_path", "")) == batch)]
        texts = [p["text"] for p in parts if p.get("type") == "text" and p["text"].strip()]
        reply = next((v for c in final[-1:] for v in c["input"].values() if isinstance(v, str)), texts[-1] if texts else "")
        seen = {int(n) for m in messages if m.get("role") == "user" and isinstance(m.get("content"), list) for p in m["content"] if p.get("type") == "tool_result"
                for n in re.findall(r"^\s*(\d+)\t", p["content"] if isinstance(p["content"], str) else "".join(x.get("text", "") for x in p["content"]), re.M)}
        missed = len(set(range(1, len(batch.read_text(encoding="utf-8").split("\n")))) - seen)
        failure = "other tool call" if other else "file not read completely" if missed else None
        times = [r["timestamp"] for r in rows if r.get("timestamp")]
        save(family, hit[1], codes_in(batch), "" if failure else reply, failure=failure, raw=reply, lines_not_read=missed, model=sorted({m["model"] for m in messages if m.get("model")}), date=times[-1] if times else None,
             other_tool_calls=[[c["name"], str(c["input"])[:200]] for c in other])
        print(hit[1], "saved", f"FAILED, {failure}" if failure else "")


DENY = json.dumps({"permissions": {"allow": [], "ask": [], "deny": [f"{x}(*)" for x in ("command", "read_file", "write_file", "read_url", "execute_url", "mcp")]}})


def gemini(folder: Path, model: str, run: int) -> None:
    """1 fresh CLI session per batch. The batch goes in as text, and file, shell, page and MCP access are denied for the session.
    Web search has no deny rule, so a batch with any tool event is saved without a reply, which makes all its items fail.
    Stops at the first error, so that a quota limit does not burn the remaining batches; start it again to go on."""
    agy = shutil.which("agy") or shutil.which("agy", path=os.path.expandvars(r"%LOCALAPPDATA%\agy\bin"))
    if not agy:
        raise SystemExit("agy is not installed")
    for batch in sorted(folder.glob(f"run{run}-*/items.txt")):
        name = batch.parent.name
        if (RATINGS / "gemini" / f"{name}.json").exists():
            continue
        message = json.dumps({"event": "user", "message": {"content": batch.read_text(encoding="utf-8")}}) + "\n"
        with tempfile.TemporaryDirectory() as empty:
            r = subprocess.run([agy, "--input-format", "stream-json", "--output-format", "stream-json", "--model", model, "--sandbox", "--no-server",
                                "--settings", DENY], input=message, cwd=empty, capture_output=True, text=True, encoding="utf-8", timeout=900)
            left = [p.name for p in Path(empty).iterdir()]
        events = []
        for line in r.stdout.splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                events.append({"event": "not JSON"})
        date = time.strftime("%Y-%m-%dT%H:%M:%S")
        steps = [e.get("step_update") or {} for e in events]
        tools = [x for x in steps if x.get("step_type") == "tool"]
        used = next((e["init"].get("model") for e in events if e.get("event") == "init"), None)
        result = next((e["result"] for e in reversed(events) if e.get("event") == "result"), {})
        if not tools and (r.returncode or result.get("status") != "SUCCESS" or not result.get("response") or used != model):
            (RATINGS / "gemini").mkdir(parents=True, exist_ok=True)
            (RATINGS / "gemini" / f"error-{name}-{date.replace(':', '')}.txt").write_text(r.stdout + "\n--- stderr\n" + r.stderr, encoding="utf-8")
            raise SystemExit(f"{name}: exit {r.returncode}, model {used}, {result.get('status')}: {(result.get('error') or r.stderr)!s:.500}")
        save("gemini", name, codes_in(batch), "" if tools else result["response"], failure="tool event" if tools else None, tool_events=tools,
             model=used, date=date, usage=result.get("usage"), steps=dict(Counter(x["step_type"] for x in steps if "step_type" in x)),
             left_behind=left, notices=r.stderr, raw=r.stdout)
        print(name, "saved", f"FAILED, {len(tools)} tool events" if tools else "", flush=True)


def agree(family: str) -> dict:
    items = load_items()
    runs, failed = ratings(family, items)
    out = {"family": family, "items": len(items), "valid_ratings": [len(r) for r in runs], "failed": [dict(Counter(f.values())) for f in failed]}
    if all(runs):
        out |= inside(runs)
        out["majority_answers"] = dict(Counter(majority([r[c] for r in runs if c in r])["answer"] for c in items))
    return out


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "make":
        make(args[0], Path(args[1]))
    elif command == "collect":
        collect(args[0], Path(args[1]), Path(args[2]))
    elif command == "gemini":
        gemini(Path(args[0]), args[1], int(args[2]))
    elif command == "agree":
        print(json.dumps(agree(args[0]), indent=1))
