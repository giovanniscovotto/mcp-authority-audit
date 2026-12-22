"""Draw the graphs of the README from results/. Run: python docs/charts.py"""
import json
from pathlib import Path

ROOT = Path(__file__).parent.parent
THEMES = {"light": {"bg": "#ffffff", "ink": "#191919", "soft": "#666666", "grid": "#e3e3e3", "mark": "#257de0",
                    "greys": ["#9a9a9a", "#c4c4c4", "#e3e3e3"]},
          "dark": {"bg": "#0d1117", "ink": "#efefef", "soft": "#9c9c9c", "grid": "#30363d", "mark": "#338ced",
                   "greys": ["#7d8590", "#4d5560", "#2b323b"]}}


def text(x, y, s, fill, size=14, extra=""):
    return f'<text x="{x:g}" y="{y:g}" fill="{fill}" font-size="{size}" {extra}>{s}</text>'


def svg(h, title, desc, body, t):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 {h}" width="760" height="{h}" role="img" '
            f'aria-label="{title}. {desc}" font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif">\n'
            f'<rect width="760" height="{h}" fill="{t["bg"]}"/>\n'
            + "\n".join([text(16, 28, title, t["ink"], 16, 'font-weight="600"'), *body]) + "\n</svg>\n")


def servers(t):
    test, score = (json.loads((ROOT / "results" / f).read_text()) for f in ("test.json", "score.json"))
    total, empty = test["all"]["servers"], test["all"]["servers_without_extracted_tools"]
    rated, claim = score["test"]["servers"], score["test"]["agreed_claims"]["servers"]
    parts = [("at least 1 tool labelled as a claim", claim), ("labelled tools, no agreed claim", rated - claim),
             ("tools found, none labelled", total - empty - rated), ("no tools found by the extractor", empty)]
    body, x = [], 16
    for i, ((name, n), c) in enumerate(zip(parts, [t["mark"], *t["greys"]])):
        w = 728 * n / total
        body.append(f'<rect x="{x:.1f}" y="46" width="{w - 2:.1f}" height="28" rx="4" fill="{c}"/>')
        lx, ly = 16 + 364 * (i % 2), 102 + 24 * (i // 2)
        body += [f'<rect x="{lx}" y="{ly - 11}" width="12" height="12" rx="3" fill="{c}"/>',
                 text(lx + 20, ly, f'<tspan font-weight="600">{n}</tspan> {name}', t["ink"])]
        x += w
    return svg(142, f"The {total} test servers", "; ".join(f"{n} {name}" for name, n in parts), body, t)


def precision(t):
    s = json.loads((ROOT / "results/score.json").read_text())["test"]["settled only"]["agreed"]
    rows = [("Parameter names only", "regex"), ("Static flow", "flow"), ("Static flow with ambiguous", "flow with ambiguous")]
    at = lambda v: 230 + 500 * v
    body = []
    for v in (0, .25, .5, .75, 1):
        body += [f'<line x1="{at(v)}" x2="{at(v)}" y1="46" y2="172" stroke="{t["grid"]}"/>',
                 text(at(v), 192, f"{v:.0%}", t["soft"], 12, 'text-anchor="middle"')]
    said = []
    for i, (name, key) in enumerate(rows):
        p, lo, hi = s[key]["precision"]
        y = 74 + 40 * i
        said.append(f"{name} {p:.0%}, interval {lo:.0%} to {hi:.0%}")
        body += [text(16, y + 5, name, t["ink"]),
                 f'<line x1="{at(lo):.1f}" x2="{at(hi):.1f}" y1="{y}" y2="{y}" stroke="{t["mark"]}" stroke-width="2" stroke-linecap="round"/>',
                 f'<circle cx="{at(p):.1f}" cy="{y}" r="6" fill="{t["mark"]}" stroke="{t["bg"]}" stroke-width="2"/>',
                 text(at(p), y - 12, f"{p:.0%}", t["ink"], 13, 'text-anchor="middle" font-weight="600"')]
    return svg(206, "Share of marked tools that are claims (dot), with 95% interval (line)", "; ".join(said), body, t)


def charts():
    return {f"{f.__name__}-{name}.svg": f(t) for f in (servers, precision) for name, t in THEMES.items()}


if __name__ == "__main__":
    for name, s in charts().items():
        (ROOT / "docs" / name).write_text(s, encoding="utf-8", newline="\n")
