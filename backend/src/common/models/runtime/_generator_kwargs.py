"""Pydantic schemas validating simulation timestamp generator kwargs."""

from pydantic import BaseModel, ConfigDict, Field

_DEFAULT_STEP_INTERVAL_DAYS = 90
_MIN_STEP_INTERVAL_DAYS = 1


class FixedDeltaGeneratorKwargs(BaseModel):
    """Validate keyword arguments stored for ``FixedDeltaTimestampGenerator``."""

    model_config = ConfigDict(extra="forbid")
    days: int = Field(default=_DEFAULT_STEP_INTERVAL_DAYS, ge=_MIN_STEP_INTERVAL_DAYS)
