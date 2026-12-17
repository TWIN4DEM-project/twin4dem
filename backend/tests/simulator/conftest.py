from unittest.mock import MagicMock, patch

import pytest
from channels.layers import BaseChannelLayer

from common.dto import (
    AggrandisementUnitPath,
    SimulationStepResult,
    ExecutiveSubmodelResult,
    SubmodelType,
    VbarSubmodelResult,
)
from common.models import (
    Institution,
    InstitutionBranch,
    InstitutionKind,
    InstitutionTimeFrame,
    OfficeHolding,
    OfficeSpan,
    Party,
    PartyPosition,
    PartyPositionTimeFrame,
    PartyPositionType,
    Person,
)


@pytest.fixture
def channel_layer():
    mock = MagicMock(name="mock channel layer", spec=BaseChannelLayer)
    with patch("simulator.tasks.get_channel_layer", return_value=mock):
        yield mock


@pytest.fixture
def simulation(executive_simulation):
    return executive_simulation


@pytest.fixture
def cabinet(simulation, simulation_institution):
    return simulation_institution(simulation, InstitutionBranch.EXECUTIVE)


@pytest.fixture
def approved(request):
    return bool(getattr(request, "param", False))


@pytest.fixture
def aggrandisement_path(request) -> AggrandisementUnitPath:
    return getattr(request, "param", None)


@pytest.fixture
def executive_submodel_output(simulation, approved, aggrandisement_path):
    return SimulationStepResult(
        step_no=0,
        simulation_id=simulation.id,
        results=[
            ExecutiveSubmodelResult(
                approved=approved,
                votes={"1": 1},
                type=SubmodelType.Cabinet,
                path=aggrandisement_path,
            )
        ],
    ).model_dump(mode="json", by_alias=True)


@pytest.fixture
def vbar_approved(request):
    return bool(getattr(request, "param", False))


@pytest.fixture
def vbar_result(request, vbar_approved, aggrandisement_path):
    result_type = (
        SubmodelType.Court
        if aggrandisement_path == "decree"
        else SubmodelType.Parliament
    )
    default = VbarSubmodelResult(
        approved=vbar_approved, votes={"1": 1}, vbar=1.0, type=result_type
    )
    return getattr(request, "param", default)


@pytest.fixture
def make_institution(default_country, dt):
    def _(
        branch: InstitutionBranch,
        label: str,
        size: int = 6,
        payload: dict | None = None,
        valid_from=None,
        valid_to=None,
        timelines=(),
        framed: bool = True,
        kind: InstitutionKind | None = None,
    ) -> Institution:
        target_kind = (
            kind
            or InstitutionKind.objects.filter(country=default_country, branch=branch)
            .order_by("id")
            .first()
        )
        inst = Institution.objects.create(
            kind=target_kind,
            label=label,
            size=size,
            payload=payload if payload is not None else {},
        )
        if framed:
            frame = InstitutionTimeFrame.objects.create_for(
                inst,
                valid_from=dt(*valid_from) if valid_from else None,
                valid_to=dt(*valid_to) if valid_to else None,
            )
            frame.timelines.set(timelines)
        return inst

    return _


@pytest.fixture
def add_office_span(default_country, dt):
    def _(
        institution: Institution,
        name: str,
        *,
        is_head: bool = False,
        can_vote: bool = True,
        is_full_member: bool = True,
        valid_from=None,
        valid_to=None,
        timelines=(),
        person: Person | None = None,
    ) -> OfficeSpan:
        holder = person or Person.objects.create(name=name, country=default_country)
        holding, _ = OfficeHolding.objects.get_or_create(person=holder)
        span = OfficeSpan.objects.create_for(
            holding,
            institution=institution,
            is_head=is_head,
            can_vote=can_vote,
            is_full_member=is_full_member,
            valid_from=dt(*valid_from) if valid_from else None,
            valid_to=dt(*valid_to) if valid_to else None,
        )
        span.timelines.set(timelines)
        return span

    return _


@pytest.fixture
def add_party_position(default_country, dt):
    def _(
        label: str,
        position: PartyPositionType,
        *,
        chamber: Institution | None = None,
        valid_from=None,
        valid_to=None,
        timelines=(),
        framed: bool = True,
        party: Party | None = None,
    ) -> PartyPosition:
        target_party = (
            party
            or Party.objects.get_or_create(country=default_country, label=label)[0]
        )
        pos = PartyPosition.objects.create(
            party=target_party, chamber=chamber, position=position
        )
        if framed:
            frame = PartyPositionTimeFrame.objects.create_for(
                pos,
                valid_from=dt(*valid_from) if valid_from else None,
                valid_to=dt(*valid_to) if valid_to else None,
            )
            frame.timelines.set(timelines)
        return pos

    return _
