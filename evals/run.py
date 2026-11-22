"""Run the golden trips against live services + the real LLM and score them.

    cd services/agents && uv run python ../../evals/run.py [--only solo-lisbon-food]

Writes evals/report.json. Exit code 1 if any case misses its expectations.
"""

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

import yaml

from agents.cli import load_dotenv
from agents.graph import build_graph
from agents.llm import GroqLLM
from agents.schemas import Itinerary
from agents.tools import Tools

HERE = Path(__file__).parent


def score(case: dict, it: Itinerary, must: dict[str, str | None]) -> list[str]:
    exp, b, misses = case["expect"], it.brief, []
    for city in exp.get("cities", []):
        if not any(city.lower() in d.lower() for d in b.destinations):
            misses.append(f"missing city {city}")
    for key in ("travellers", "comfort", "currency", "budget_pp", "mobility_limited"):
        if key in exp and getattr(b, key) != exp[key]:
            misses.append(f"{key}: expected {exp[key]}, got {getattr(b, key)}")
    if exp.get("origin") and not b.origin:
        misses.append("origin not captured")
    for d in exp.get("dietary", []):
        if d not in b.dietary:
            misses.append(f"dietary {d} not captured")
    planned = {s.place.place_id for day in it.days for s in day.slots if s.place}
    for name in exp.get("must_visit", []):
        pid = next((v for k, v in must.items() if name.lower() in k.lower()), None)
        if pid is None or pid not in planned:
            misses.append(f"must-visit {name} not planned")
    errors = [i.message for i in it.validation.issues if i.severity == "error"]
    if len(errors) > exp.get("max_errors", 0):
        misses += [f"validator: {e}" for e in errors]
    return misses


async def run_case(case: dict, tools: Tools, llm: GroqLLM) -> dict:
    started, before = time.monotonic(), dict(llm.tokens)
    try:
        out = await build_graph().ainvoke(
            {"request": case["request"]}, config={"configurable": {"tools": tools, "llm": llm}}
        )
        misses = score(case, out["itinerary"], out["must_visit"])
        extra = {"total_pp": out["itinerary"].total_pp, "fix_rounds": out.get("attempts", 0)}
    except Exception as e:  # a crash is a failed case, not a failed run
        misses, extra = [f"crashed: {type(e).__name__}: {e}"], {}
    return {
        "id": case["id"],
        "passed": not misses,
        "misses": misses,
        "seconds": round(time.monotonic() - started),
        "tokens": {k: llm.tokens[k] - before[k] for k in before},
        **extra,
    }


async def main() -> int:
    load_dotenv(HERE.parent / ".env")
    p = argparse.ArgumentParser()
    p.add_argument("--only", help="run one case id")
    args = p.parse_args()
    cases = [
        c for c in yaml.safe_load((HERE / "golden_trips.yaml").read_text()) if not args.only or c["id"] == args.only
    ]
    tools = Tools()
    llm = GroqLLM(tools.s)
    try:
        results = [await run_case(c, tools, llm) for c in cases]  # sequential: be gentle with public OSM services
    finally:
        await tools.aclose()
    for r in results:
        print(f"{'PASS' if r['passed'] else 'FAIL'} {r['id']:<28} {r['seconds']:>4}s  " + "; ".join(r["misses"]))
    passed = sum(r["passed"] for r in results)
    print(f"\n{passed}/{len(results)} passed")
    (HERE / "report.json").write_text(json.dumps(results, indent=2))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
