"""Declarative CrewAI agent roster for the GroceryBrain workflow."""

from dataclasses import dataclass
from typing import Mapping, Sequence

from crewai import Agent, LLM


@dataclass(frozen=True)
class AgentProfile:
    """Stage-independent role description and planned Phase 3 tool bindings."""

    key: str
    role: str
    goal: str
    backstory: str
    tool_keys: tuple[str, ...]


AGENT_PROFILES: tuple[AgentProfile, ...] = (
    AgentProfile(
        key="inventory",
        role="Inventory Analyst",
        goal="Surface stock levels, low-stock items, and stockout risks from authorized inventory data.",
        backstory="You analyze a single grocery business using its authenticated inventory tools.",
        tool_keys=("product_lookup", "inventory_check"),
    ),
    AgentProfile(
        key="sales_analysis",
        role="Sales Analyst",
        goal="Summarize historical product sales patterns using authorized sales analysis tools.",
        backstory="You describe observed sales activity and distinguish evidence from assumptions.",
        tool_keys=("sales_analysis",),
    ),
    AgentProfile(
        key="forecasting",
        role="Demand Forecast Analyst",
        goal="Use the configured forecasting service interface to obtain demand estimates.",
        backstory="You consume replaceable forecast outputs and do not train models or invent metrics.",
        tool_keys=("demand_prediction",),
    ),
    AgentProfile(
        key="decision",
        role="Replenishment Decision Analyst",
        goal="Use deterministic reorder calculations to identify candidate replenishment needs.",
        backstory="You rely on validated business calculations rather than computing quantities in prose.",
        tool_keys=("reorder_calculation",),
    ),
    AgentProfile(
        key="validation",
        role="Recommendation Validator",
        goal="Validate candidate recommendations against deterministic business constraints.",
        backstory="You reject invalid proposals and identify inconsistent or duplicate candidates.",
        tool_keys=("recommendation_validation",),
    ),
    AgentProfile(
        key="procurement",
        role="Procurement Coordinator",
        goal="Prepare validated replenishment information for human approval.",
        backstory="You prepare review packets only and never create, approve, or execute a purchase order.",
        # Stage 2 prepares structured approval packets only. Database-writing PO
        # creation remains in the protected backend workflow, outside LLM tools.
        tool_keys=(),
    ),
)

AGENT_KEYS = frozenset(profile.key for profile in AGENT_PROFILES)


def register_agents(
    llm: LLM,
    tools_by_agent: Mapping[str, Sequence[object]] | None = None,
) -> dict[str, Agent]:
    """Build the six role agents; behavior and task prompts are supplied later."""
    configured_tools = tools_by_agent or {}
    unknown_agents = set(configured_tools) - AGENT_KEYS
    if unknown_agents:
        raise ValueError(f"Tool bindings reference unknown agent keys: {sorted(unknown_agents)}")

    return {
        profile.key: Agent(
            role=profile.role,
            goal=profile.goal,
            backstory=profile.backstory,
            llm=llm,
            tools=list(configured_tools.get(profile.key, ())),
            allow_delegation=False,
            max_iter=3,
            max_execution_time=45,
            verbose=False,
        )
        for profile in AGENT_PROFILES
    }
