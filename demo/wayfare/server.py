"""Demo stage: the real API + worker on :8010, with scripted model replies so a recording is repeatable and needs no key.

Only the model is scripted (the answers below). Places, opening hours, routes, timing, costs, checks, votes and
edits are the real pipeline on live OpenStreetMap data. With GROQ_API_KEY set, pass --live to use the real model.
"""

import asyncio
import os
import re
import sys
from datetime import date
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql://wayfare:wayfare@localhost:5432/wayfare_demo")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/1")
os.environ.setdefault("WEB_URL", "http://localhost:3010")
os.environ.setdefault("RUN_WORKER", "1")
os.environ.setdefault("WAYFARE_ENV", "dev")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services/api"))

import uvicorn  # noqa: E402
from agents.concierge import ConciergeDecision  # noqa: E402
from agents.group import GroupPlan, MemberPrefs  # noqa: E402
from agents.schemas import DayDraft, DayPlanDraft, PlannedStop, TripBrief  # noqa: E402

from api import limits, worker  # noqa: E402

START, END = date(2027, 4, 15), date(2027, 4, 18)  # Thu–Sun
MUST = ["Jerónimos Monastery", "Pastéis de Belém", "Time Out Market", "Miradouro da Senhora do Monte"]

# key: (name in the candidate list, kind, minutes, cost, why)
STOPS = {
    "carmo": ("Museu Arqueológico do Carmo", "activity", 75, 7, "A roofless Gothic church, open to the sky."),
    "comercio": ("Comércio Square", "activity", 40, 0, "The big riverside square. Good light before lunch."),
    "cathedral": ("Lisbon Cathedral", "activity", 45, 5, "The city's oldest church, on the way up to the castle."),
    "castle": ("São Jorge Castle", "activity", 90, 15, "Ramparts with the widest view over the old town."),
    "jeronimos": ("Jerónimos Monastery", "activity", 90, 18, "Sam's must-see. Go first, before the queue builds."),
    "pasteis": ("Pastéis de Belém", "activity", 35, 5, "Leo's must-have: custard tarts, still warm."),
    "coach": ("National Coach Museum", "activity", 60, 15, "Gilded royal carriages, two minutes from the tarts."),
    "maat": ("Museum of Art, Architecture and Technology", "activity", 75, 11, "Walk the roof for the river view."),
    "timeout": ("Time Out Market", "meal", 75, 18, "One table, many kitchens, so everyone finds something."),
    "tibetanos": ("Os Tibetanos", "meal", 75, 16, "Long-running vegetarian kitchen with a garden terrace."),
    "gurkha": ("Gurkha", "meal", 80, 17, "Nepalese, with a long vegetarian list."),
    "quesa": ("Quesa Café", "meal", 60, 11, "A light lunch on the lanes below the castle."),
    "temple": ("The Food Temple", "meal", 80, 17, "Plant-based plates on the Mouraria steps."),
    "gandhi": ("Gandhi Palace", "meal", 75, 15, "Plenty of vegetarian dishes, right in Baixa."),
    "brasileira": ("A Brasileira", "meal", 45, 9, "The classic Chiado café."),
    "nacional": ("Confeitaria Nacional", "meal", 45, 9, "Old pastry house on Figueira square."),
    "gulbenkian": ("Calouste Gulbenkian Museum", "activity", 100, 14, "One great collection instead of five museums."),
    "estufa": ("Estufa Fria", "activity", 55, 4, "Ferns, pools and shade, under a slatted roof."),
    "fado": ("Museu do Fado", "activity", 60, 5, "The story of Lisbon's music, in Alfama."),
    "monte": ("Miradouro da Senhora do Monte", "activity", 45, 0, "The highest viewpoint in town."),
    "vicente": ("Igreja de São Vicente de Fora", "activity", 50, 8, "Tiled cloisters and a quiet rooftop."),
    "estrela": ("Estrela Basilica of the Sacred Heart", "activity", 40, 0, "White dome, and a park across the road."),
    "campo": ("Mercado de Campo de Ourique", "meal", 75, 16, "The neighbourhood's own food market."),
}
PLANS = {  # by (comfort, pace): how the day planner's prompt tells the options apart
    ("budget", "balanced"): [
        ("Old town on foot", "carmo comercio nacional cathedral castle gandhi"),
        ("Belém by the river", "jeronimos pasteis maat timeout gurkha"),
        ("Hills and music", "vicente quesa fado monte temple"),
        ("A slow Sunday", "estrela campo"),
    ],
    ("mid", "balanced"): [
        ("Old town and the castle", "carmo comercio nacional cathedral castle temple"),
        ("Belém by the river", "jeronimos pasteis coach maat timeout gurkha"),
        ("Gardens and hills", "gulbenkian estufa tibetanos monte gandhi"),
        ("A slow Sunday", "estrela campo"),
    ],
    ("mid", "relaxed"): [
        ("Old town and a long dinner", "carmo brasileira castle temple"),
        ("Belém, tarts first", "jeronimos pasteis maat timeout gurkha"),
        ("Gardens, then the best view", "gulbenkian tibetanos monte gandhi"),
        ("Market Sunday", "estrela campo"),
    ],
}


class ScriptedLLM:
    def __init__(self, _settings: object) -> None:
        self.tokens = {"input": 0, "output": 0}

    async def structured(self, _size, schema, _system, user):
        await asyncio.sleep(0.8)
        return {ConciergeDecision: concierge, GroupPlan: group_plan, DayPlanDraft: day_plan}[schema](user)


def concierge(prompt: str) -> ConciergeDecision:
    ask = prompt.rstrip().splitlines()[-1]
    if "swap" in ask:
        reply = "Good idea. I'll trade the museum for a garden on Saturday and leave the rest alone."
        return ConciergeDecision(action="refine", reply=reply, quick_replies=[], request=ask.split("@wayfare ")[-1])
    reply = "On it. Four days in Lisbon for three, 15 to 18 April, under €700 each, with vegetarian food every day."
    return ConciergeDecision(action="plan", reply=reply, quick_replies=[], request="")


def group_plan(_: str) -> GroupPlan:
    def member(name: str, **kw) -> MemberPrefs:
        blank = dict.fromkeys(["budget_pp", "comfort", "pace", "available_from", "available_to"])
        lists = {k: [] for k in ("interests", "dietary", "must_visit", "avoid")}
        return MemberPrefs(**{"member": name, "mobility_limited": False, **blank, **lists, **kw})

    def option(label: str, comfort: str, pace: str) -> TripBrief:
        return TripBrief(label=label, destinations=["Lisbon, Portugal"], start=START, end=END, travellers=3,
                         currency="EUR", comfort=comfort, pace=pace, interests=["food", "viewpoints"])  # fmt: skip

    return GroupPlan(
        members=[
            member("Maya", budget_pp=700, interests=["food", "viewpoints"], must_visit=MUST[2:]),
            member("Sam", dietary=["vegetarian"], must_visit=MUST[:1]),
            member("Leo", available_from=START, available_to=END, must_visit=MUST[1:2]),
        ],
        variants=[
            option("Budget-smart", "budget", "balanced"),
            option("Best of Lisbon", "mid", "balanced"),
            option("Food lover's", "mid", "relaxed"),
        ],
    )


def day_plan(prompt: str) -> DayPlanDraft:
    comfort, pace = re.search(r"comfort (\w+), pace (\w+)", prompt).groups()  # type: ignore[union-attr]
    ids = {name: pid for pid, name in re.findall(r"^(osm:\S+) \| (.+?) \| ", prompt, re.M)}
    days = []
    for i, (theme, keys) in enumerate(PLANS[comfort, pace]):
        if "Change requested by the travellers" in prompt:  # the one change the story asks for
            keys = keys.replace("gulbenkian", "estufa")
        stops = []
        for key in keys.split():
            name, kind, minutes, cost, why = STOPS[key]
            pid = ids.get(name) or next((p for n, p in ids.items() if n.startswith(name)), None)
            if pid is None:
                print(f"demo: {name!r} is not in the candidate list", flush=True)
                continue
            stops.append(PlannedStop(place_id=pid, kind=kind, duration_min=minutes, est_cost=cost, description=why, tips=[]))  # fmt: skip
        days.append(DayDraft(day_index=i, theme=theme, stops=stops))
    return DayPlanDraft(days=days)


if __name__ == "__main__":
    limits.LIMITS.update(dict.fromkeys(limits.LIMITS, (10_000, 60)))  # many takes in a row
    if "--live" not in sys.argv:
        worker.GroqLLM = ScriptedLLM  # type: ignore[assignment,misc]
    uvicorn.run("api.main:app", port=8010, log_level="warning")
