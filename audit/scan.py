"""Run extract and flow on 1 folder. Reads files as text, never imports them, sends nothing.

    python -m audit.scan path/to/server
"""
import sys
from collections import Counter
from pathlib import Path

from audit.collect import excluded
from audit.extract import Repo
from audit.flow import analyse, verdict


def scan(folder: Path) -> tuple[Repo, list]:
    paths = {p.relative_to(folder).as_posix(): p for p in sorted(folder.rglob("*.py"))}
    repo = Repo({name: p.read_text(encoding="utf-8", errors="replace") for name, p in paths.items()
                 if not excluded(name) and not name.startswith("build/")})
    return repo, [(t, analyse(repo, t)) for t in repo.tools()]


def main(folder: str) -> None:
    if not Path(folder).is_dir():
        sys.exit(f"not a folder: {folder}")
    repo, tools = scan(Path(folder))
    for tool, rows in tools:
        for r in rows:
            if r["status"] != "none":
                print(f"{'ambiguous' if r['status'] == 'ambiguous' else 'FLAGGED':<10}{r['class']}  {tool.name}({r['param']})  {tool.file}:{tool.line}")
                print(*(f"             {why}" for why in r["why"][:2]), sep="\n")
    marks = Counter(verdict(rows) for _, rows in tools)
    print(f"{len(repo.files)} files, {len(tools)} tools: {marks['flagged']} flagged, {marks['ambiguous']} ambiguous, {marks['none']} not marked")
    for reason, n in Counter(f["reason"] for f in repo.failures).items():
        print(f"not read: {n} x {reason}")


if __name__ == "__main__":
    main(*sys.argv[1:2] or sys.exit(__doc__))
