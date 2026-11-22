"""The planning graphs (PRD §3 / ARCHITECTURE §2).

intake → research → route_plan → candidates → (transport ‖ lodging) → day_plan → schedule → validate
                                                                         ▲──────── fix (≤2) ────┘
"""

from langgraph.graph import END, START, StateGraph

from agents import nodes
from agents.nodes import PlanState


def build_graph():
    g = StateGraph(PlanState)
    g.add_node("intake", nodes.intake)
    g.add_node("research", nodes.research)
    g.add_node("route_plan", nodes.route_plan)
    g.add_node("candidates", nodes.candidates)
    g.add_node("transport", nodes.transport)
    g.add_node("lodging", nodes.lodging)
    g.add_node("day_plan", nodes.day_plan)
    g.add_node("schedule", nodes.schedule)
    g.add_node("validate", nodes.validate_node)

    g.add_edge(START, "intake")
    g.add_edge("intake", "research")
    g.add_edge("research", "route_plan")
    g.add_edge("route_plan", "candidates")
    g.add_edge("candidates", "transport")
    g.add_edge("candidates", "lodging")
    g.add_edge(["transport", "lodging"], "day_plan")  # waits for both
    g.add_edge("day_plan", "schedule")
    g.add_edge("schedule", "validate")
    g.add_conditional_edges("validate", nodes.after_validate, {"day_plan": "day_plan", "done": END})
    return g.compile()


def build_refine_graph():
    """Re-enter at the day planner with a stored itinerary (`nodes.state_from`) and an instruction."""
    g = StateGraph(PlanState)
    g.add_node("day_plan", nodes.day_plan)
    g.add_node("schedule", nodes.schedule)
    g.add_node("validate", nodes.validate_node)
    g.add_edge(START, "day_plan")
    g.add_edge("day_plan", "schedule")
    g.add_edge("schedule", "validate")
    g.add_conditional_edges("validate", nodes.after_validate, {"day_plan": "day_plan", "done": END})
    return g.compile()
