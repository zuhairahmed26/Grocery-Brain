"""Validated boundary contracts for future CrewAI grocery workflows."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class GroceryCrewRequest(BaseModel):
    """Non-sensitive workflow input; authentication context is supplied separately."""

    model_config = ConfigDict(extra="forbid")

    product_ids: list[str] = Field(min_length=1, max_length=100)


class RecommendationDraft(BaseModel):
    """Agent proposal contract that cannot represent approval or execution."""

    model_config = ConfigDict(extra="forbid")

    product_id: str = Field(min_length=1)
    recommended_quantity: int = Field(gt=0)
    reasoning: list[str] = Field(min_length=1)
    status: Literal["pending_approval"] = "pending_approval"
    requires_human_approval: Literal[True] = True


class GroceryCrewOutput(BaseModel):
    """Structured result envelope for the future staged workflow."""

    model_config = ConfigDict(extra="forbid")

    summary: str
    recommendations: list[RecommendationDraft] = Field(default_factory=list)
