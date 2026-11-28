"""Validated boundary contracts for future CrewAI grocery workflows."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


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
    recommendations: list[RecommendationDraft]


class InventoryProductResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: str = Field(min_length=1)
    current_stock: int = Field(ge=0)
    reorder_level: int = Field(ge=0)
    reorder_quantity: int = Field(ge=0)
    status: Literal["Active", "Backordered", "Discontinued"]
    below_reorder_level: bool

    @model_validator(mode="after")
    def check_threshold_flag(self):
        if self.below_reorder_level != (self.current_stock < self.reorder_level):
            raise ValueError("below_reorder_level must match stock and threshold")
        return self


class InventoryTaskOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data_available: bool
    products: list[InventoryProductResult]
    unavailable_product_ids: list[str]
    validation_notes: list[str]

    @model_validator(mode="after")
    def availability_matches_results(self):
        if self.data_available != bool(self.products):
            raise ValueError("Inventory availability must match whether product data is present")
        return self


class SalesProductSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: str = Field(min_length=1)
    transaction_lines: int = Field(ge=0)
    units_sold: float = Field(ge=0)
    gross_sales: float = Field(ge=0)
    period_start: str | None = None
    period_end: str | None = None
    trend_observations: list[str]


class SalesAnalysisTaskOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data_available: bool
    products: list[SalesProductSummary]
    data_quality_observations: list[str]

    @model_validator(mode="after")
    def availability_matches_results(self):
        has_sales_records = any(product.transaction_lines > 0 for product in self.products)
        if self.data_available != has_sales_records:
            raise ValueError("Sales availability must match whether transaction lines are present")
        return self


class ProductForecastResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: str = Field(min_length=1)
    forecast_available: bool
    predicted_demand: float | None = Field(default=None, ge=0)
    horizon: str | None = None
    methodology: str | None = None
    uncertainty_information: str | None = None
    limitation: str | None = None

    @model_validator(mode="after")
    def require_supported_forecast_details(self):
        if self.forecast_available and not all((self.predicted_demand is not None, self.horizon, self.methodology)):
            raise ValueError("Available forecasts require demand, horizon, and methodology")
        if not self.forecast_available and self.predicted_demand is not None:
            raise ValueError("Unavailable forecasts cannot contain a predicted demand")
        if not self.forecast_available and not self.limitation:
            raise ValueError("Unavailable forecasts must explain the limitation")
        return self


class ForecastingTaskOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    products: list[ProductForecastResult] = Field(min_length=1)
    methodology: str


class ReplenishmentProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposal_id: str = Field(min_length=1)
    product_id: str = Field(min_length=1)
    current_stock: int = Field(ge=0)
    reorder_level: int = Field(ge=0)
    predicted_demand: float | None = Field(default=None, ge=0)
    recommended_quantity: int = Field(gt=0)
    reasoning: list[str] = Field(min_length=1)
    status: Literal["pending_validation"] = "pending_validation"
    requires_human_approval: Literal[True] = True

    @model_validator(mode="after")
    def reference_product_as_run_local_proposal_id(self):
        if self.proposal_id != self.product_id:
            raise ValueError("Stage 2 proposal_id must equal its product_id")
        return self


class DecisionTaskOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposals: list[ReplenishmentProposal]
    no_replenishment_product_ids: list[str]

    @model_validator(mode="after")
    def one_proposal_per_product(self):
        ids = [proposal.product_id for proposal in self.proposals]
        if len(ids) != len(set(ids)):
            raise ValueError("Decision output may contain only one proposal per product")
        no_replenishment = self.no_replenishment_product_ids
        if len(no_replenishment) != len(set(no_replenishment)):
            raise ValueError("No-replenishment product identifiers must be unique")
        if set(ids) & set(no_replenishment):
            raise ValueError("A product cannot have both a proposal and a no-replenishment result")
        return self


class ProposalValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposal_id: str = Field(min_length=1)
    product_id: str = Field(min_length=1)
    valid: bool
    findings: list[str]
    required_corrections: list[str]

    @model_validator(mode="after")
    def proposal_reference_matches_product(self):
        if self.proposal_id != self.product_id:
            raise ValueError("proposal_id must match the product_id for this run-local proposal")
        return self

    @model_validator(mode="after")
    def invalid_proposal_explains_findings(self):
        if not self.valid and not (self.findings or self.required_corrections):
            raise ValueError("Invalid proposals must include findings or required corrections")
        return self


class ValidationTaskOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    results: list[ProposalValidationResult]

    @model_validator(mode="after")
    def unique_proposal_results(self):
        ids = [result.proposal_id for result in self.results]
        if len(ids) != len(set(ids)):
            raise ValueError("Each proposal may have only one validation result")
        return self


class ProcurementPreparation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposal_id: str = Field(min_length=1)
    product_id: str = Field(min_length=1)
    validated: Literal[True] = True
    recommendation_id: str | None = None
    recommended_quantity: int = Field(gt=0)
    approval_required: Literal[True] = True
    execution_eligible: Literal[False] = False
    preparation_notes: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def proposal_reference_matches_product(self):
        if self.proposal_id != self.product_id:
            raise ValueError("proposal_id must match the product_id for this run-local proposal")
        return self


class ProcurementTaskOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preparations: list[ProcurementPreparation]
    awaiting_human_approval: bool

    @model_validator(mode="after")
    def approval_state_matches_preparations(self):
        ids = [prep.proposal_id for prep in self.preparations]
        if len(ids) != len(set(ids)):
            raise ValueError("Each validated proposal may have only one procurement preparation")
        if self.awaiting_human_approval != bool(self.preparations):
            raise ValueError("Human approval is pending exactly when preparations exist")
        return self
