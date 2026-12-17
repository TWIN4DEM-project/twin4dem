"""Pydantic DTOs for submodel and step execution results."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from common.dto._basic import AggrandisementUnitPath, SubmodelType


class SubmodelResult(BaseModel):
    """Base outcome DTO emitted by an individual simulation submodel."""

    type: SubmodelType
    approved: bool
    votes: dict[str, Optional[int]] = Field(default_factory=dict)


class ExecutiveSubmodelResult(SubmodelResult):
    """Outcome DTO emitted by the executive cabinet submodel."""

    type: Literal[SubmodelType.Cabinet]
    path: AggrandisementUnitPath


class VbarSubmodelResult(SubmodelResult):
    """Outcome DTO emitted by legislative and judiciary submodels."""

    type: Literal[SubmodelType.Court, SubmodelType.Parliament]
    vbar: float


class SimulationStepResult(BaseModel):
    """Aggregate result payload carried across Celery tasks for one step."""

    model_config = ConfigDict(
        validate_by_alias=True, validate_by_name=True, alias_generator=to_camel
    )
    step_no: int
    simulation_id: int
    simulation_timestamp: datetime | None = None
    results: list[ExecutiveSubmodelResult | VbarSubmodelResult]
