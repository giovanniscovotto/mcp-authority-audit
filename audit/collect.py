"""Build the sample by the rule in docs/SAMPLING.md.

    python -m audit.collect          # writes private/frame.json, private/sample.json, private/src/*.zip

Third-party source is only ever read as text. It is stored in zip files that this script writes itself, so no
path or file from a repository is created on disk and nothing can be imported by accident.
"""
import hashlib
import io
import json
import re
import subprocess
import tarfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

PRIVATE = Path(__file__).resolve().parent.parent / "private"
SEED = "mcp-authority-audit-2026-12-22"
QUERY = "topic:mcp-server language:Python fork:false archived:false pushed:>=2025-12-22"
STARS = ["10..11", "12..14", "15..18", "19..25", "26..40", "41..70", "71..150", "151..500", ">=501"]
SIZE, DEV, MAX_KB = 200, 50, 200 * 1024
SKIP_DIRS = {"test", "tests", "testing", "example", "examples", "doc", "docs", "demo", "demos", "benchmark", "benchmarks",
             "venv", ".venv", "site-packages", "node_modules", "vendor", "third_party"}
IMPORTS = re.compile(r"^\s*(?:from|import)\s+(?:mcp|fastmcp)\b", re.M)
TOOLS = re.compile(r"\.tool\b|add_tool|list_tools|inputSchema|input_schema")


def gh(*args: str) -> bytes:
    for attempt in range(4):
        r = subprocess.run(["gh", "api", *args], capture_output=True)
        if r.returncode == 0:
            return r.stdout
        if b"rate limit" in r.stderr.lower():
            time.sleep(30)
        elif b"HTTP 4" in r.stderr:
            break
    raise RuntimeError(r.stderr.decode(errors="replace").strip())


def excluded(path: str) -> bool:
    p = PurePosixPath(path)
    return bool(SKIP_DIRS & {x.lower() for x in p.parts[:-1]}) or p.name.startswith("test_") \
        or p.name.endswith("_test.py") or p.name == "conftest.py"


def frame() -> list[dict]:
    rows: dict[str, dict] = {}
    for stars in STARS:
        page, total = 1, 1
        while (page - 1) * 100 < total:
            out = json.loads(gh("-X", "GET", "search/repositories", "-f", f"q={QUERY} stars:{stars}", "-f", "per_page=100", "-f", f"page={page}"))
            total = out["total_count"]
            assert total <= 1000, f"star range {stars} has {total} repositories: split it"
            assert not out["incomplete_results"], f"incomplete search for {stars}"
            for r in out["items"]:
                rows[r["full_name"].lower()] = {k: r[k] for k in ("full_name", "size", "stargazers_count", "default_branch")}
            page += 1
            time.sleep(2.1)  # 30 searches per minute
    return sorted(rows.values(), key=lambda r: hashlib.sha256(f"{SEED}:{r['full_name'].lower()}".encode()).hexdigest())


def python_files(tar_gz: bytes) -> dict[str, str]:
    out = {}
    with tarfile.open(fileobj=io.BytesIO(tar_gz), mode="r:gz") as tar:
        for m in tar:
            path = m.name.partition("/")[2]
            if m.isfile() and path.endswith(".py") and m.size <= 2_000_000 and not excluded(path):
                out[path] = tar.extractfile(m).read().decode("utf-8", errors="replace")
    return out


def check(repo: dict) -> dict:
    """Download 1 repository at its head commit. Returns the row with `skip` set to a reason, or None."""
    row = {"repo": repo["full_name"], "stars": repo["stargazers_count"], "skip": None}
    if repo["size"] > MAX_KB:
        return {**row, "skip": "larger than 200 MB"}
    try:
        row["sha"] = json.loads(gh(f"repos/{repo['full_name']}/commits/{repo['default_branch']}"))["sha"]
        files = python_files(gh(f"repos/{repo['full_name']}/tarball/{row['sha']}"))
    except (RuntimeError, tarfile.TarError) as e:
        return {**row, "skip": f"download failed: {str(e)[:120]}"}
    if not any(IMPORTS.search(t) for t in files.values()):
        return {**row, "skip": "no import of mcp or fastmcp"}
    if not any(TOOLS.search(t) for t in files.values()):
        return {**row, "skip": "no tool registration text"}
    row["zip"] = repo["full_name"].replace("/", "__") + ".zip"
    with zipfile.ZipFile(PRIVATE / "src" / row["zip"], "w", zipfile.ZIP_DEFLATED) as z:
        for path, text in sorted(files.items()):
            z.writestr(path, text)
    return row


def mark_copies(walked: list[dict]) -> None:
    """Copied repository: half or more of its Python files (500 bytes or more) are in 1 earlier repository."""
    seen: list[tuple[str, set]] = []
    for row in walked:
        if row["skip"]:
            continue
        with zipfile.ZipFile(PRIVATE / "src" / row["zip"]) as z:
            files = {hashlib.sha256(z.read(i)).digest() for i in z.infolist() if i.file_size >= 500}
        row["copy_of"] = next((name for name, other in seen if files and len(files & other) * 2 >= len(files)), None)
        seen.append((row["repo"], files))


def main():
    (PRIVATE / "src").mkdir(parents=True, exist_ok=True)
    frame_file = PRIVATE / "frame.json"
    if not frame_file.exists():
        frame_file.write_text(json.dumps({"read_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "query": QUERY, "repos": frame()}, indent=1), encoding="utf-8")
    repos = json.loads(frame_file.read_text(encoding="utf-8"))["repos"]
    print(f"frame: {len(repos)} repositories", flush=True)
    sample_file = PRIVATE / "sample.json"
    walked = json.loads(sample_file.read_text(encoding="utf-8")) if sample_file.exists() else []  # continue the walk
    kept = [r for r in walked if not r["skip"]]
    taken, owners, i = len(kept), {r["repo"].split("/")[0].lower() for r in kept}, len(walked)
    assert [r["repo"] for r in walked] == [r["full_name"] for r in repos[:i]], "sample does not follow the frame order"
    with ThreadPoolExecutor(8) as pool:
        while taken < SIZE:  # downloads run ahead in batches of 16, decisions are made strictly in order
            batch, i = repos[i:i + 16], i + 16
            for repo, row in zip(batch, pool.map(check, batch)):
                owner = repo["full_name"].split("/")[0].lower()
                if taken == SIZE:
                    break
                if owner in owners:
                    row["skip"] = "owner already in sample"
                if not row["skip"]:
                    taken += 1
                    owners.add(owner)
                walked.append(row)
            print(f"walked {len(walked)}, taken {taken}", flush=True)
    mark_copies(walked)
    for n, row in enumerate((r for r in walked if not r["skip"]), 1):
        row["split"] = "dev" if n <= DEV else "test"
    data = json.dumps(walked, indent=1)
    sample_file.write_text(data, encoding="utf-8", newline="\n")
    skips: dict[str, int] = {}
    for r in walked:
        if r["skip"]:
            skips[r["skip"].split(":")[0]] = skips.get(r["skip"].split(":")[0], 0) + 1
    print(json.dumps({"frame": len(repos), "walked": len(walked), "taken": taken, "skipped": skips,
                      "copied_repositories": sum(bool(r.get("copy_of")) for r in walked),
                      "sample_sha256": hashlib.sha256(data.encode()).hexdigest()}, indent=1))


if __name__ == "__main__":
    main()
