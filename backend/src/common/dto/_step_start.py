"""Pydantic DTO for simulation step start WebSocket payloads."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class StepStartPayload(BaseModel):
    """Validate optional start overrides received when starting a simulation run."""

    model_config = ConfigDict(
        validate_by_alias=True, validate_by_name=True, alias_generator=to_camel
    )
    valid_at: datetime | None = None
