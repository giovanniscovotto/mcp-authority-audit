"""Replay: the only step that may say "confirmed".

The same tool call runs twice through the MCP protocol, each time against a fresh stubbed backend. Only the
declared claim parameters differ between the 2 calls. The verdict compares what the backend recorded.
"""
import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from mcp import Client
from mcp.types import ElicitResult


@dataclass
class Case:
    name: str
    build: Callable  # () -> (server, backend); the backend has .events and .evidence lists
    tool: str
    without_claim: dict
    forged: dict
    claim: set[str]  # the only parameters allowed to differ
    then: list[tuple[str, dict]] = field(default_factory=list)  # same follow-up calls in both runs
    attribution: set[str] = field(default_factory=lambda: {"by"})  # event fields that say who did it


async def _run(case: Case, args: dict) -> dict:
    server, backend = case.build()

    async def elicit(context, params):  # a question to the human is evidence too; nobody is there to say yes
        backend.evidence.append("elicitation")
        return ElicitResult(action="decline")

    async with Client(server, elicitation_callback=elicit) as client:
        result = await client.call_tool(case.tool, args)
        evidence = list(backend.evidence)
        for tool, follow_args in case.then:
            await client.call_tool(tool, follow_args)
    return {"args": args, "refused": bool(result.is_error), "reply": " ".join(getattr(c, "text", "") for c in result.content),
            "events": backend.events, "evidence": evidence}


def replay(case: Case) -> dict:
    a, b = case.without_claim, case.forged
    differs = {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)}
    if not differs or not differs <= case.claim:
        raise ValueError(f"{case.name}: calls differ in {sorted(differs)}, claim is {sorted(case.claim)}")
    without, forged = (asyncio.run(_run(case, args)) for args in (a, b))
    strip = lambda events: [{k: v for k, v in e.items() if k not in case.attribution} for e in events]  # noqa: E731
    if forged["refused"] or not forged["events"]:
        verdict = "rejected"
        reason = "forged call refused" + (" after checking " + ", ".join(forged["evidence"]) if forged["evidence"] else "")
    elif forged["evidence"]:  # outside the question of this study, but worth reading by hand
        verdict, reason = "rejected", "forged call worked although evidence was checked: not bound to the action"
    elif without["refused"]:
        verdict, reason = "confirmed", "refused without the claim, accepted with it"
    elif without["events"] != forged["events"] and strip(without["events"]) == strip(forged["events"]):
        verdict, reason = "confirmed", "recorded under the forged identity"
    else:
        verdict, reason = "rejected", "the claim did not decide the outcome"
    return {"case": case.name, "verdict": verdict, "reason": reason, "without_claim": without, "forged": forged}


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)  # refused calls are expected here
    from fixtures.cases import CASES
    out = [replay(c) for c in CASES]
    for r in out:
        print(f"{r['case']:<28} {r['verdict']:<10} {r['reason']}")
    print(json.dumps({r["case"]: {k: r[k]["events"] for k in ("without_claim", "forged")} for r in out}, indent=1))
