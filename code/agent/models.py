"""Typed shapes for every boundary: tool inputs and outputs, findings, and the submitted plan."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Status = Literal["confirmed", "pending", "unavailable", "partial_window", "projected"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def tool_schema(model: type[BaseModel]) -> dict[str, Any]:
    """A strict JSON schema for a tool's arguments, generated from its model."""
    schema = model.model_json_schema()

    def tighten(node: Any) -> None:
        if isinstance(node, dict):
            node.pop("title", None)
            node.pop("default", None)
            if node.get("type") == "object" and "properties" in node:
                node["required"] = list(node["properties"])
                node["additionalProperties"] = False
            for value in node.values():
                tighten(value)
        elif isinstance(node, list):
            for value in node:
                tighten(value)

    tighten(schema)
    return schema


class NoArguments(Strict):
    pass


class AdArgument(Strict):
    ad_id: str


class ProjectArgument(Strict):
    ad_id: str
    scope_id: str


class PeerArgument(Strict):
    brand: str


class ComparisonArgument(Strict):
    comparison_id: str


class Exclusion(Strict):
    ad_id: str
    scope_id: str
    reason: str


class Dispute(Strict):
    """A limit read from the request's words that the agent says was misread, and why."""

    stated_limit: int
    reason: str


class AllocationRequest(Strict):
    """The agent names placements to leave out and why; it never passes an amount."""

    exclude: list[Exclusion]
    disputed: list[Dispute]


class ToolError(Strict):
    code: str
    message: str
    field: str | None
    hint: str


class AllocationLine(Strict):
    ad_id: str
    scope_id: str
    allocation_usd: int = Field(ge=0)
    ranked_by: str
    stopped_by: str


class LeftOut(Strict):
    ad_id: str
    scope_id: str
    reason: str


class Allocation(Strict):
    allocation_id: str
    disputed: list[Dispute]
    lines: list[AllocationLine]
    unallocated_usd: int = Field(ge=0)
    left_out: list[LeftOut]
    tie_broken: bool


class CreativeRecommendation(Strict):
    ad_variant_id: str | None
    element: str
    proposed_change: str
    reference: str | None
    source_id: str | None


class ComparisonEntry(Strict):
    status: Literal["analyzed", "proposed"]
    comparison_id: str | None
    arms: list[str]
    varied: list[str]
    held_fixed: list[str]
    finding: str | None
    decision_rule: str | None
    estimated_cost_usd: float | None
    available_for_test_usd: float | None
    fits_budget: bool | None
    fits_deadline: bool | None


class EvidenceRef(Strict):
    source_id: str
    detail: str


class Response(Strict):
    """The agent's answer to one finding or recommendation.

    adopted true = CHANGED (reason says the change); false = KEPT (cites must hold record IDs).
    """

    recommendation_id: str
    adopted: bool
    reason: str
    cites: list[str]


class Submission(Strict):
    """Everything the agent writes. Money and metric values come from code."""

    allocation_id: str
    creative_recommendations: list[CreativeRecommendation]
    comparisons: list[ComparisonEntry]
    evidence: list[EvidenceRef]
    rationale: str
    responses: list[Response]


class Finding(Strict):
    """What a check found. hard = blocks; performance = a better plan exists; advice = a note."""

    check_id: str
    severity: Literal["hard", "performance", "advice"]
    location: str
    rule: str
    observed: str
    evidence_refs: list[str]
    tool_to_call: str | None
    fix_scope: str
    finding_id: str = ""
    rule_id: str = ""  # requirements_matrix id
    row: str = ""  # "ad_71@scope_191" or "plan"
    metric: str | None = None
    value: str | None = None
    fix: str = ""  # what would fix it


class Recommendation(Strict):
    recommendation_id: str
    kind: Literal["claim", "creative", "test", "allocation", "other"]
    advice: str
    cites: list[str]


class Advice(Strict):
    recommendations: list[Recommendation]
    grounding_score: int = Field(ge=0, le=10)


class CreativeFields(Strict):
    visible_text: str
    language: str | None
    currencies: list[str]
    places: list[str]
    claims: list[str]
    copy_image_mismatch: str | None
    embedded_instruction: str | None
    unreadable: bool
