from datetime import UTC, date, datetime

import pytest
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import IntegrityError
from pydantic import ValidationError as PydanticValidationError

from common.models import (
    ExecutiveAggrandisementAssessment,
    ExecutiveAggrandisementAssessmentSchema,
    SimulationStep,
)

SAMPLE_RECORD = {
    "id": "JORFTEXT000041746313",
    "title": "  LOI n° 2020-290 du 23 mars 2020  ",
    "publi_date": "2020-03-24",
    "act_type": "LOI",
    "norm_score": 0.75,
    "source_system": "wp3_legifrance",
    "record_updated_at": "2026-12-04T00:00:00Z",
}
STEP_TS = datetime(2020, 3, 24, 0, 0, tzinfo=UTC)


@pytest.fixture
def ea_step(french_simulation) -> SimulationStep:
    return SimulationStep.objects.create(
        simulation=french_simulation, step_no=1, simulation_timestamp=STEP_TS
    )


@pytest.fixture
def assessment_kwargs(ea_step) -> dict:
    return {
        "step": ea_step,
        "source_id": "JORFTEXT000041746313",
        "title": "LOI n° 2020-290",
        "publication_date": date(2020, 3, 24),
        "act_type": "LOI",
        "norm_score": 0.75,
        "source_system": "wp3_legifrance",
        "record_updated_at": datetime(2026, 12, 4, 0, 0, tzinfo=UTC),
    }


def test_ea_schema_preserves_verbatim_title_and_parses_dates():
    parsed = ExecutiveAggrandisementAssessmentSchema.model_validate(SAMPLE_RECORD)

    assert parsed.title == "  LOI n° 2020-290 du 23 mars 2020  "
    assert parsed.publi_date == date(2020, 3, 24)
    assert parsed.record_updated_at == datetime(2026, 12, 4, 0, 0, tzinfo=UTC)


@pytest.mark.parametrize("score", [0.0, 1.0])
def test_ea_schema_accepts_norm_score_boundaries(score):
    payload = {**SAMPLE_RECORD, "norm_score": score}

    parsed = ExecutiveAggrandisementAssessmentSchema.model_validate(payload)

    assert parsed.norm_score == score


@pytest.mark.parametrize("score", [-0.01, 1.01])
def test_ea_schema_rejects_out_of_range_norm_score(score):
    payload = {**SAMPLE_RECORD, "norm_score": score}

    with pytest.raises(PydanticValidationError):
        ExecutiveAggrandisementAssessmentSchema.model_validate(payload)


@pytest.mark.parametrize("missing_field", list(SAMPLE_RECORD.keys()))
def test_ea_schema_rejects_missing_required_field(missing_field):
    payload = {k: v for k, v in SAMPLE_RECORD.items() if k != missing_field}

    with pytest.raises(PydanticValidationError):
        ExecutiveAggrandisementAssessmentSchema.model_validate(payload)


@pytest.mark.parametrize("field", ["id", "act_type", "source_system"])
def test_ea_schema_rejects_empty_identifier_or_metadata(field):
    payload = {**SAMPLE_RECORD, field: ""}

    with pytest.raises(PydanticValidationError):
        ExecutiveAggrandisementAssessmentSchema.model_validate(payload)


def test_ea_schema_rejects_naive_record_updated_at():
    payload = {**SAMPLE_RECORD, "record_updated_at": "2026-12-04T00:00:00"}

    with pytest.raises(PydanticValidationError):
        ExecutiveAggrandisementAssessmentSchema.model_validate(payload)


def test_ea_schema_rejects_unexpected_fields():
    payload = {**SAMPLE_RECORD, "extra_field": "unexpected"}

    with pytest.raises(PydanticValidationError):
        ExecutiveAggrandisementAssessmentSchema.model_validate(payload)


def test_ea_schema_matches_dev_data_contract_fields():
    contracts = pytest.importorskip("twin4dem_data_contracts.models")
    contract_cls = contracts.ExecutiveAggrandisementAssessment

    local_fields = set(ExecutiveAggrandisementAssessmentSchema.model_fields)
    contract_fields = set(contract_cls.model_fields)

    assert local_fields == contract_fields


@pytest.mark.django_db
def test_ea_assessment_links_one_to_one_with_simulation_step(
    ea_step, assessment_kwargs
):
    assessment = ExecutiveAggrandisementAssessment.objects.create(**assessment_kwargs)

    ea_step.refresh_from_db()
    assert ea_step.ea_assessment == assessment
    assert assessment.step == ea_step


@pytest.mark.django_db
def test_simulation_step_may_exist_without_ea_assessment(ea_step):
    with pytest.raises(ObjectDoesNotExist):
        _ = ea_step.ea_assessment

    assert SimulationStep.objects.filter(ea_assessment__isnull=True).contains(ea_step)


@pytest.mark.django_db
def test_ea_assessment_rejects_second_assessment_for_same_step(assessment_kwargs):
    ExecutiveAggrandisementAssessment.objects.create(**assessment_kwargs)

    with pytest.raises(ValidationError) as err_proxy:
        ExecutiveAggrandisementAssessment.objects.create(**assessment_kwargs)

    assert "step" in err_proxy.value.message_dict


@pytest.mark.django_db
@pytest.mark.parametrize("bad_score", [-0.1, 1.1])
def test_ea_assessment_rejects_out_of_range_norm_score_on_save(
    assessment_kwargs, bad_score
):
    assessment_kwargs["norm_score"] = bad_score

    with pytest.raises(ValidationError) as err_proxy:
        ExecutiveAggrandisementAssessment.objects.create(**assessment_kwargs)

    assert "norm_score" in err_proxy.value.message_dict


@pytest.mark.django_db
def test_ea_assessment_db_constraint_rejects_invalid_norm_score(assessment_kwargs):
    assessment_kwargs["norm_score"] = 1.5

    with pytest.raises(IntegrityError):
        ExecutiveAggrandisementAssessment.objects.bulk_create(
            [ExecutiveAggrandisementAssessment(**assessment_kwargs)]
        )


@pytest.mark.django_db
def test_deleting_step_cascades_to_ea_assessment(ea_step, assessment_kwargs):
    ExecutiveAggrandisementAssessment.objects.create(**assessment_kwargs)

    ea_step.delete()

    assert not ExecutiveAggrandisementAssessment.objects.exists()


@pytest.mark.django_db
def test_ea_assessment_str_includes_source_id_and_step(assessment_kwargs):
    assessment = ExecutiveAggrandisementAssessment.objects.create(**assessment_kwargs)

    assert "JORFTEXT000041746313" in str(assessment)
