from datetime import UTC, date, datetime
import io
import json
import math
from pathlib import Path
import zipfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from common.models import (
    ExecutiveAggrandisementAssessment,
    FixedDeltaGeneratorKwargs,
    Institution,
    OfficeHolding,
    OfficeSpan,
    Party,
    PartyPosition,
    PartyPositionTimeFrame,
    PartyPositionType,
    PathSubmodelInfo,
    Person,
    Simulation,
    SimulationLogEntry,
    SimulationStep,
    SimulationSubmodelLogEntry,
    SubmodelType,
    UserSettings,
    VbarSubmodelInfo,
    default_simulation_start_date,
)


def test_post_success_basic_data(admin_client):
    response = admin_client.post("/api/v1/simulation/")

    assert response.status_code == 201
    data = response.json()
    assert data["createdAt"] is not None
    assert data["currentStep"] == 0
    assert data["id"] is not None
    assert data["officeRetentionSensitivity"] == 5.0
    assert data["socialInfluenceSusceptibility"] == 0.5
    assert "params" in data and len(data["params"]) == 3


def test_post_does_not_create_static_runtime_rows(admin_client):
    initial_institutions = Institution.objects.count()

    response = admin_client.post("/api/v1/simulation/")

    assert response.status_code == 201
    assert Institution.objects.count() == initial_institutions


def test_post_success_cabinet_is_created(admin_client):
    response = admin_client.post("/api/v1/simulation/")

    data = response.json()
    first_param = data["params"][0]
    assert first_param["type"] == "cabinet"
    cabinet_settings = first_param["cabinet"]
    assert cabinet_settings["id"] == 1
    assert cabinet_settings["label"] == "Testland government"
    assert cabinet_settings["probabilityFor"] == 0.7
    assert cabinet_settings["connectivityDegree"] == 3

    ministers = cabinet_settings["ministers"]
    assert len(ministers) == 15
    assert len([m for m in ministers if m["isPrimeMinister"]]) == 1
    pm = next(m for m in ministers if m["isPrimeMinister"])
    assert pm["influence"] == 1.0
    assert len(pm["neighboursOut"]) == len(ministers) - 1
    assert len(pm["weights"]) == 6
    assert all(0 <= x <= 1 for x in pm["weights"])
    assert round(sum(pm["weights"])) == 1
    minister_dict = {m["id"]: m for m in ministers}
    for m in ministers:
        assert len(m["weights"]) == 6
        assert all(0 <= x <= 1 for x in m["weights"])
        assert round(sum(m["weights"])) == 1, f"sum of weights of {m["id"]} != 1"
        if not m["isPrimeMinister"]:
            assert (
                len(m["neighboursOut"]) <= 3
            ), f"minister {m["id"]} has invalid out-degree"
        for out_n in m["neighboursOut"]:
            assert m["id"] in minister_dict[out_n]["neighboursIn"]
        for in_n in m["neighboursIn"]:
            assert m["id"] in minister_dict[in_n]["neighboursOut"]


def test_post_success_parliament_is_created(admin_client, admin_user):
    admin_settings = UserSettings.objects.get(user=admin_user)
    admin_settings.parliament_opposition_probability_for = 0.8
    admin_settings.parliament_majority_probability_for = 0.42
    admin_settings.save()

    response = admin_client.post("/api/v1/simulation/")

    data = response.json()
    parliament_param = data["params"][1]
    assert parliament_param["type"] == "parliament"
    parliament = parliament_param["parliament"]
    assert parliament["id"] == 2
    assert parliament["label"] == "Testland parliament"
    assert parliament["majorityProbabilityFor"] == 0.42
    assert parliament["oppositionProbabilityFor"] == 0.8
    mps = parliament["members"]
    assert len(mps) == 100
    heads = 0
    for mp in mps:
        heads += mp["isHead"]
        assert mp["partyLabel"] in ("majority", "opposition")
        assert mp["partyPosition"] in ("majority", "opposition")
        assert math.isclose(sum(mp["weights"]), 1)

    assert heads == 2


def test_post_judiciary_is_created(admin_client, admin_user):
    admin_settings = UserSettings.objects.get(user=admin_user)
    admin_settings.court_probability_for = 0.42
    admin_settings.save()

    response = admin_client.post("/api/v1/simulation/")

    data = response.json()
    court_param = data["params"][2]
    assert court_param["type"] == "court"
    court = court_param["court"]
    assert court["id"] == 3
    assert court["label"] == "Testland court"
    assert court["probabilityFor"] == 0.42
    judges = court["judges"]
    assert len(judges) == 5
    heads = 0
    for judge in judges:
        heads += judge["isPresident"]
        assert math.isclose(sum(judge["weights"]), 1)
        assert judge["partyLabel"] in ("majority", "opposition")
        assert judge["partyPosition"] in ("majority", "opposition")
    assert heads == 1
    president = next(judge for judge in judges if judge["isPresident"])
    assert president["influence"] == 1.0


def test_post_anonymous_forbidden(client):
    response = client.get("/api/v1/simulation/")

    assert response.status_code == 403
    assert response.json() == {
        "detail": "Authentication credentials were not provided."
    }


def test_list_success(admin_client):
    admin_client.post("/api/v1/simulation/")
    response = admin_client.get("/api/v1/simulation/")

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["createdAt"] is not None
    assert data[0]["updatedAt"] is not None
    assert data[0]["id"] == 1
    assert data[0]["currentStep"] == 0
    assert data[0]["status"] == "new"
    assert data[0]["label"] == "random simulation 1"


def test_list_anonymous_forbidden(client):
    response = client.get("/api/v1/simulation/")

    assert response.status_code == 403
    assert response.json() == {
        "detail": "Authentication credentials were not provided."
    }


def test_patch_success(admin_client):
    admin_client.post("/api/v1/simulation/")
    response = admin_client.patch(
        "/api/v1/simulation/1/",
        data=json.dumps({"status": "complete"}),
        content_type="application/json",
    )

    assert response.status_code == 202
    assert response.json() == {"detail": "simulation 1 updated"}


def test_patch_not_found(admin_client):
    response = admin_client.patch(
        "/api/v1/simulation/1/",
        data=json.dumps({"status": "complete"}),
        content_type="application/json",
    )

    assert response.status_code == 404


def test_patch_bad_status(admin_client):
    admin_client.post("/api/v1/simulation/")
    response = admin_client.patch(
        "/api/v1/simulation/1/",
        data=json.dumps({"status": "invalid status value"}),
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json() == {
        "status": ['"invalid status value" is not a valid choice.']
    }


def test_patch_bad_field(admin_client):
    admin_client.post("/api/v1/simulation/")
    response = admin_client.patch(
        "/api/v1/simulation/1/",
        data=json.dumps({"currentStep": 1}),
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json() == {"currentStep": ["not allowed to update field"]}


def test_patch_anonymous_forbidden(client):
    response = client.patch("/api/v1/simulation/1/")

    assert response.status_code == 403
    assert response.json() == {
        "detail": "Authentication credentials were not provided."
    }


def create_simulation_with_steps(admin_client, steps):
    """Create an approved cabinet decision and its selected branch per step."""
    response = admin_client.post("/api/v1/simulation/")
    data: dict = response.json()

    for i, step in enumerate(steps):
        if step == "judiciary":
            aggrandisement_path = "decree"
        else:
            aggrandisement_path = "legislative act"

        sim_step = SimulationStep.objects.create(
            simulation_id=data["id"],
            step_no=i + 1,
            simulation_timestamp=datetime(2026, 1, 1 + i, tzinfo=UTC),
        )
        log = SimulationLogEntry.objects.create(
            step=sim_step,
            approved=True,
            last_decision_type=step,
            aggrandisement_path=aggrandisement_path,
        )

        SimulationSubmodelLogEntry.objects.create(
            log_entry=log,
            submodel_type=SubmodelType.EXECUTIVE,
            approved=True,
            additional_info=PathSubmodelInfo(
                votes={f"{i+1}": 1}, path=aggrandisement_path
            ),
        )

        SimulationSubmodelLogEntry.objects.create(
            log_entry=log,
            submodel_type=(
                SubmodelType.JUDICIARY
                if step == "judiciary"
                else SubmodelType.LEGISLATIVE
            ),
            approved=True,
            additional_info=VbarSubmodelInfo(votes={f"{i + 1}": 1}, vbar=0.3),
        )

    return data["id"]


EXPECTED_EMPTY = []
EXPECTED_JUD = [
    {
        "type": "cabinet",
        "path": "decree",
        "approved": True,
        "votes": {"1": 1},
    },
    {"type": "court", "vbar": 0.3, "approved": True, "votes": {"1": 1}},
]

EXPECTED_LEG = [
    {
        "type": "cabinet",
        "path": "legislative act",
        "approved": True,
        "votes": {"1": 1},
    },
    {
        "type": "parliament",
        "vbar": 0.3,
        "approved": True,
        "votes": {"1": 1},
    },
]

EXPECTED_JUD_JUD = [
    {
        "type": "cabinet",
        "path": "decree",
        "approved": True,
        "votes": {"2": 1},
    },
    {"type": "court", "vbar": 0.3, "approved": True, "votes": {"2": 1}},
]

EXPECTED_LEG_LEG = [
    {
        "type": "cabinet",
        "path": "legislative act",
        "approved": True,
        "votes": {"2": 1},
    },
    {
        "type": "parliament",
        "vbar": 0.3,
        "approved": True,
        "votes": {"2": 1},
    },
]

EXPECTED_JUD_LEG = [
    {
        "type": "cabinet",
        "path": "legislative act",
        "approved": True,
        "votes": {"2": 1},
    },
    {
        "type": "parliament",
        "vbar": 0.3,
        "approved": True,
        "votes": {"2": 1},
    },
]

EXPECTED_LEG_JUD = [
    {
        "type": "cabinet",
        "path": "decree",
        "approved": True,
        "votes": {"2": 1},
    },
    {"type": "court", "vbar": 0.3, "approved": True, "votes": {"2": 1}},
]

TEST_CASES = [
    pytest.param([], EXPECTED_EMPTY, id="no_steps"),
    pytest.param(
        ["judiciary"],
        EXPECTED_JUD,
        id="judiciary",
    ),
    pytest.param(
        ["legislative"],
        EXPECTED_LEG,
        id="legislative",
    ),
    pytest.param(
        ["judiciary", "judiciary"],
        EXPECTED_JUD_JUD,
        id="judiciary_judiciary",
    ),
    pytest.param(
        ["legislative", "legislative"],
        EXPECTED_LEG_LEG,
        id="legislative_legislative",
    ),
    pytest.param(
        ["judiciary", "legislative"],
        EXPECTED_JUD_LEG,
        id="judiciary_legislative",
    ),
    pytest.param(
        ["legislative", "judiciary"],
        EXPECTED_LEG_JUD,
        id="legislative_judiciary",
    ),
]


@pytest.mark.parametrize(
    "steps, expected_results",
    TEST_CASES,
)
def test_get_simulation_with_historic_votes(admin_client, steps, expected_results):
    simulation_id = create_simulation_with_steps(admin_client, steps)
    response = admin_client.get(
        f"/api/v1/simulation/{simulation_id}/?withHistoricVotes=true"
    )

    assert response.status_code == 200
    data = response.json()
    # order: cabinet, court, parliament
    results = sorted(data["results"], key=lambda result: result["type"])
    print(results)
    assert results == expected_results


@pytest.mark.parametrize("flag", ["true", "True", "1", "yes", "Yes"])
def test_get_simulation_with_historic_votes_valid_flags(admin_client, flag):
    # create new simulation
    response = admin_client.post("/api/v1/simulation/")
    data: dict = response.json()

    response = admin_client.get(
        f"/api/v1/simulation/{data["id"]}/?withHistoricVotes={flag}"
    )

    assert response.status_code == 200
    data = response.json()
    # order: cabinet, court, parliament

    assert data.get("results") == []


@pytest.mark.parametrize("flag", ["false", "0", "", "random", "hai", "yep", None])
def test_get_simulation_with_historic_votes_invalid_flags(admin_client, flag):
    # create new simulation
    response = admin_client.post("/api/v1/simulation/")
    data: dict = response.json()

    query_params = "" if flag is None else f"?withHistoricVotes={flag}"

    response = admin_client.get(f"/api/v1/simulation/{data["id"]}/{query_params}")

    assert response.status_code == 200
    data = response.json()
    # order: cabinet, court, parliament

    print(data)

    assert data.get("results") is None


def test_post_without_user_settings_is_forbidden(admin_client, admin_user):
    admin_user.user_settings.all().delete()
    response = admin_client.post("/api/v1/simulation/")

    assert response.status_code == 403
    assert response.json()["detail"] == "User settings not found"


def test_post_with_independent_party_position_treats_it_as_opposition(
    admin_client, admin_user, dt
):
    country = UserSettings.objects.get(user=admin_user).countries.first()
    PartyPosition.objects.filter(
        party__country=country, position=PartyPositionType.OPPOSITION
    ).delete()
    swing = Party.objects.create(country=country, label="swing")
    chamber = Institution.objects.get(pk=2)
    pos = PartyPosition.objects.create(
        party=swing, chamber=chamber, position=PartyPositionType.INDEPENDENT
    )
    PartyPositionTimeFrame.objects.create_for(pos, valid_from=dt(2020))

    response = admin_client.post(
        "/api/v1/simulation/",
        data=json.dumps({"simulationStartDate": "2022-01-01"}),
        content_type="application/json",
    )

    parliament = response.json()["params"][1]["parliament"]
    swing_mps = [mp for mp in parliament["members"] if mp["partyLabel"] == "swing"]
    court = response.json()["params"][2]["court"]
    swing_judges = [j for j in court["judges"] if j["partyLabel"] == "swing"]

    assert swing_mps and all(mp["partyPosition"] == "opposition" for mp in swing_mps)
    assert swing_judges and all(
        judge["partyPosition"] == "opposition" for judge in swing_judges
    )


def test_get_simulation_historic_votes_align_with_dynamic_person_and_synthetic_ids(
    admin_client, admin_user, dt
):
    user_settings = UserSettings.objects.get(user=admin_user)
    country = user_settings.countries.first()
    cabinet = Institution.objects.get(pk=1)
    pm = Person.objects.create(name="Alice PM", country=country)
    holding = OfficeHolding.objects.create(person=pm)
    OfficeSpan.objects.create_for(
        holding, institution=cabinet, is_head=True, valid_from=dt(2020)
    )
    sim = Simulation.objects.create(
        user_settings=user_settings,
        country=country,
        timeline=user_settings.timelines.first(),
        simulation_start_date=date(2022, 1, 1),
        current_step=1,
    )
    step = SimulationStep.objects.create(
        simulation=sim,
        step_no=1,
        simulation_timestamp=dt(2022),
    )
    log = SimulationLogEntry.objects.create(
        step=step,
        approved=True,
        last_decision_type=SubmodelType.EXECUTIVE,
        aggrandisement_path="decree",
    )
    SimulationSubmodelLogEntry.objects.create(
        log_entry=log,
        submodel_type=SubmodelType.EXECUTIVE,
        approved=True,
        additional_info=PathSubmodelInfo(votes={str(pm.id): 1, "-1": 0}, path="decree"),
    )

    response = admin_client.get(f"/api/v1/simulation/{sim.id}/?withHistoricVotes=true")

    assert response.status_code == 200
    data = response.json()
    minister_ids = {str(m["id"]) for m in data["params"][0]["cabinet"]["ministers"]}
    vote_keys = set(data["results"][0]["votes"])
    assert str(pm.id) in minister_ids
    assert vote_keys <= minister_ids
    assert data["simulationTimestamp"] == "2022-01-01T00:00:00+00:00"


def test_get_simulation_with_historic_votes_returns_null_timestamp_when_unstepped(
    admin_client,
):
    sim_id = admin_client.post("/api/v1/simulation/").json()["id"]

    response = admin_client.get(f"/api/v1/simulation/{sim_id}/?withHistoricVotes=true")

    assert response.status_code == 200
    assert response.json()["simulationTimestamp"] is None


def test_post_defaults_start_date_and_timestamp_generator(admin_client):
    response = admin_client.post("/api/v1/simulation/")

    assert response.status_code == 201
    data = response.json()
    assert data["simulationStartDate"] == default_simulation_start_date().isoformat()
    assert (
        data["timestampGenerator"]
        == "simulator.timestamps.FixedDeltaTimestampGenerator"
    )
    assert data["timestampGeneratorKwargs"] is None


def test_post_accepts_custom_start_date_and_interval_kwargs(admin_client):
    response = admin_client.post(
        "/api/v1/simulation/",
        data=json.dumps(
            {
                "simulationStartDate": "2018-05-01",
                "timestampGeneratorKwargs": {"days": 30},
            }
        ),
        content_type="application/json",
    )

    assert response.status_code == 201
    data = response.json()
    assert data["simulationStartDate"] == "2018-05-01"
    assert data["timestampGeneratorKwargs"] == {"days": 30}
    sim = Simulation.objects.get(pk=data["id"])
    assert sim.simulation_start_date == date(2018, 5, 1)
    assert sim.timestamp_generator_kwargs == FixedDeltaGeneratorKwargs(days=30)


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"days": 0},
        {"days": -5},
        {"unknown": 1},
        [1, 2],
    ],
)
def test_post_rejects_invalid_timestamp_generator_kwargs(admin_client, bad_kwargs):
    response = admin_client.post(
        "/api/v1/simulation/",
        data=json.dumps({"timestampGeneratorKwargs": bad_kwargs}),
        content_type="application/json",
    )

    assert response.status_code == 400
    assert "timestamp_generator_kwargs" in response.json()


def test_post_accepts_explicit_null_timestamp_generator_kwargs(admin_client):
    response = admin_client.post(
        "/api/v1/simulation/",
        data=json.dumps({"timestampGeneratorKwargs": None}),
        content_type="application/json",
    )

    assert response.status_code == 201
    assert response.json()["timestampGeneratorKwargs"] is None


def test_list_exposes_start_date_and_generator_config(admin_client):
    admin_client.post(
        "/api/v1/simulation/",
        data=json.dumps(
            {
                "simulationStartDate": "2019-03-10",
                "timestampGeneratorKwargs": {"days": 45},
            }
        ),
        content_type="application/json",
    )

    response = admin_client.get("/api/v1/simulation/")

    assert response.status_code == 200
    item = response.json()[0]
    assert item["simulationStartDate"] == "2019-03-10"
    assert (
        item["timestampGenerator"]
        == "simulator.timestamps.FixedDeltaTimestampGenerator"
    )
    assert item["timestampGeneratorKwargs"] == {"days": 45}
    assert item["stepCount"] is None


def _ea_record(doc_id: str, publi_date: str, act_type: str = "LOI") -> dict:
    return {
        "id": doc_id,
        "title": f"Title {doc_id}",
        "publi_date": publi_date,
        "act_type": act_type,
        "norm_score": 0.5,
        "source_system": "wp3_legifrance",
        "record_updated_at": "2026-12-04T00:00:00Z",
    }


def _uploaded_ea_zip(entries: dict[str, str]) -> SimpleUploadedFile:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    return SimpleUploadedFile("ea.zip", buf.getvalue(), content_type="application/zip")


def test_post_ea_zip_creates_steps_and_assessments(admin_client):
    archive = _uploaded_ea_zip(
        {
            "FR/LOI.json": json.dumps([_ea_record("DOC-2", "2022-06-15")]),
            "FR/DECRET.json": json.dumps(
                [_ea_record("DOC-1", "2020-03-24", act_type="DECRET")]
            ),
        }
    )

    response = admin_client.post("/api/v1/simulation/", data={"file": archive})

    assert response.status_code == 201
    data = response.json()
    assert data["stepCount"] == 2
    assert data["simulationStartDate"] == "2020-03-24"
    assert (
        data["timestampGenerator"]
        == "simulator.timestamps.EaAssessmentTimestampGenerator"
    )
    assert data["timestampGeneratorKwargs"] is None
    steps = list(
        SimulationStep.objects.filter(simulation_id=data["id"]).order_by("step_no")
    )
    assert [(s.step_no, s.simulation_timestamp) for s in steps] == [
        (1, datetime(2020, 3, 24, 0, 0, tzinfo=UTC)),
        (2, datetime(2022, 6, 15, 0, 0, tzinfo=UTC)),
    ]
    assessments = list(
        ExecutiveAggrandisementAssessment.objects.filter(
            step__simulation_id=data["id"]
        ).order_by("step__step_no")
    )
    assert [a.source_id for a in assessments] == ["DOC-1", "DOC-2"]


def test_post_ea_zip_overrides_start_date_and_timestamp_generator(admin_client):
    archive = _uploaded_ea_zip(
        {"FR/LOI.json": json.dumps([_ea_record("DOC-1", "2020-03-24")])}
    )

    response = admin_client.post(
        "/api/v1/simulation/",
        data={
            "file": archive,
            "simulationStartDate": "2099-01-01",
            "timestampGenerator": "simulator.timestamps.FixedDeltaTimestampGenerator",
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert data["simulationStartDate"] == "2020-03-24"
    assert (
        data["timestampGenerator"]
        == "simulator.timestamps.EaAssessmentTimestampGenerator"
    )
    assert data["timestampGeneratorKwargs"] is None


def test_post_ea_zip_rejects_invalid_archive_and_saves_nothing(admin_client):
    bad_file = SimpleUploadedFile(
        "bad.zip", b"not a zip", content_type="application/zip"
    )

    response = admin_client.post("/api/v1/simulation/", data={"file": bad_file})

    assert response.status_code == 400
    assert "file" in response.json()
    assert not Simulation.objects.exists()
    assert not SimulationStep.objects.exists()
    assert not ExecutiveAggrandisementAssessment.objects.exists()


def test_post_ea_zip_imports_sample_france_archive(admin_client):
    sample_zip = (
        Path(__file__).resolve().parents[3] / "data" / "FR-20261217T163837Z-1-001.zip"
    )
    if not sample_zip.is_file():
        pytest.skip("Sample FR archive not present")

    upload = SimpleUploadedFile(
        sample_zip.name, sample_zip.read_bytes(), content_type="application/zip"
    )
    response = admin_client.post("/api/v1/simulation/", data={"file": upload})

    assert response.status_code == 201
    data = response.json()
    assert data["stepCount"] == 3865
    assert data["simulationStartDate"] == "2010-01-03"
    assert (
        ExecutiveAggrandisementAssessment.objects.filter(
            step__simulation_id=data["id"]
        ).count()
        == 3865
    )
