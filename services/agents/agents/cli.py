"""Plan a trip from the terminal.

    uv run python -m agents.cli "5 days in Lisbon and Porto in March, mid budget, €1200, love food" \
        --origin "London, United Kingdom" --json trip.json
"""

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

from agents.graph import build_graph
from agents.llm import GroqLLM, LLMError
from agents.schemas import Itinerary
from agents.tools import Tools


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and not line.lstrip().startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip('"'))


def render(it: Itinerary) -> str:
    b, cur = it.brief, it.brief.currency
    out = [
        f"\n{' → '.join(d.split(',')[0] for d in b.destinations)} · {b.start:%d %b} – {b.end:%d %b %Y} · "
        f"{b.travellers} traveller(s) · {b.comfort}, {b.pace}"
    ]
    for leg in it.legs:
        est = " (est.)" if leg.cost_is_estimate else ""
        out.append(
            f"  {leg.mode:>6} {leg.from_name} → {leg.to_name}  {leg.depart:%a %d %b %H:%M}–{leg.arrive:%H:%M}"
            f"  {leg.cost or 0:.0f} {cur}{est}  {leg.why}"
        )
    for st in it.stays:
        out.append(
            f"  hotel  {st.name}, {st.check_in:%d %b}–{st.check_out:%d %b}  {st.nightly:.0f} {cur}/night"
            f"{' (est.)' if st.cost_is_estimate else ''}"
        )
    for d in it.days:
        wx = f" · {d.weather.summary} {d.weather.t_max:.0f}°" if d.weather and d.weather.t_max is not None else ""
        out.append(
            f"\nDay {it.days.index(d) + 1} · {d.date:%a %d %b} · {d.city.split(',')[0]} · {d.theme}{wx}"
            f" · {d.subtotal:.0f} {cur}"
        )
        for s in d.slots:
            if s.leg_in and s.leg_in.duration_min > 1:
                lines = ", ".join(st.line for st in s.leg_in.steps if st.line) if s.leg_in.steps else ""
                out.append(f"        ↳ {s.leg_in.mode} {s.leg_in.duration_min} min {lines}".rstrip())
            tag = "★" if s.source == "must_visit" else " "
            out.append(
                f"  {s.start:%H:%M}–{s.end:%H:%M} {tag} {s.place.name if s.place else s.kind}"
                f"  ({s.cost or 0:.0f} {cur})"
            )
            if s.description:
                out.append(f"        {s.description}")
            out += [f"        ⚠ {w}" for w in s.warnings]
    br = ", ".join(f"{k} {v:.0f}" for k, v in it.cost_breakdown.items())
    out.append(f"\nTotal per person: {it.total_pp:.0f} {cur}  ({br})")
    if b.budget_pp:
        out.append(f"Budget per person: {b.budget_pp:.0f} {cur}")
    issues = [i for i in it.validation.issues]
    out.append(
        "Checks: all passed" if not issues else "Checks:\n" + "\n".join(f"  [{i.severity}] {i.message}" for i in issues)
    )
    out.append("\n" + " · ".join(it.attributions))
    return "\n".join(out)


async def run(request: str, origin: str | None, json_path: str | None) -> int:
    tools = Tools()
    try:
        llm = GroqLLM(tools.s)
    except LLMError as e:
        await tools.aclose()
        print(f"error: {e}", file=sys.stderr)
        return 2
    if origin:
        request += f"\nI'm travelling from {origin}."
    started = time.monotonic()
    final: dict = {}
    try:
        async for mode, chunk in build_graph().astream(
            {"request": request},
            config={"configurable": {"tools": tools, "llm": llm}},
            stream_mode=["custom", "values"],
        ):
            if mode == "custom":
                print(f"… {chunk['progress']}", file=sys.stderr)
            else:
                final = chunk
    finally:
        await tools.aclose()
    it: Itinerary = final["itinerary"]
    print(render(it))
    print(
        f"\n{time.monotonic() - started:.0f} s · tokens in {llm.tokens['input']} / out {llm.tokens['output']}",
        file=sys.stderr,
    )
    if json_path:
        await asyncio.to_thread(Path(json_path).write_text, it.model_dump_json(indent=2))
    return 0 if it.validation.ok else 1


def main() -> None:
    load_dotenv(Path.cwd() / ".env")
    load_dotenv(Path(__file__).resolve().parents[3] / ".env")
    p = argparse.ArgumentParser(description="Plan a trip with Wayfare's agents")
    p.add_argument("request", help="What you want, in plain words")
    p.add_argument("--origin", help='Where you travel from, "City, Country"')
    p.add_argument("--json", help="Also write the itinerary JSON here")
    args = p.parse_args()
    sys.exit(asyncio.run(run(args.request, args.origin, args.json)))


if __name__ == "__main__":
    main()
