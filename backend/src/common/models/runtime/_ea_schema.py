"""Pydantic schema validating executive aggrandisement assessment payloads."""

from datetime import date

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

_MIN_NORM_SCORE = 0.0
_MAX_NORM_SCORE = 1.0
_MIN_TEXT_LENGTH = 1
_SOURCE_ID_MAX_LENGTH = 255
_SHORT_TEXT_MAX_LENGTH = 100


class ExecutiveAggrandisementAssessmentSchema(BaseModel):
    """Validate a single executive aggrandisement assessment record.

    Mirrors the ``executive-aggrandisement-assessment`` v0.1.0 data contract
    without jurisdiction-specific document identifier patterns so archives
    from any supported country validate uniformly.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        min_length=_MIN_TEXT_LENGTH,
        max_length=_SOURCE_ID_MAX_LENGTH,
    )
    title: str
    publi_date: date
    act_type: str = Field(
        min_length=_MIN_TEXT_LENGTH,
        max_length=_SHORT_TEXT_MAX_LENGTH,
    )
    norm_score: float = Field(ge=_MIN_NORM_SCORE, le=_MAX_NORM_SCORE)
    source_system: str = Field(
        min_length=_MIN_TEXT_LENGTH,
        max_length=_SHORT_TEXT_MAX_LENGTH,
    )
    record_updated_at: AwareDatetime
