from datetime import datetime
from typing import Any

from common.models import (
    CabinetPayload,
    ChamberPayload,
    CourtPayload,
    Institution,
    InstitutionBranch,
    OfficeSpan,
    Simulation,
    SimulationSubmodelLogEntry,
    SubmodelType,
)
from simulator.adapters import CouncilAdapter, GovernmentAdapter, ParliamentAdapter
from simulator.db._generators import AgentGenerator
from simulator.db._resolvers import (
    InstitutionResolver,
    OfficeSpanResolver,
    PartySeatResolver,
)
from simulator.executive import Government, Minister
from simulator.judiciary import Council, Judge
from simulator.legislative import Parliament


def _load_context(
    simulation_id: int, step_no: int | None, valid_at: datetime | None
) -> tuple[Simulation, datetime, int]:
    simulation = Simulation.objects.select_related(
        "user_settings", "timeline", "country"
    ).get(pk=simulation_id)
    at = simulation.valid_at if valid_at is None else valid_at
    step = 0 if step_no is None else step_no
    return simulation, at, step


def _resolve_chamber(resolver: InstitutionResolver, at: datetime) -> Institution | None:
    try:
        return resolver.resolve(InstitutionBranch.LEGISLATIVE, at).institution
    except ValueError:
        return None


def _resolve_spans(
    simulation: Simulation, institution: Institution | None, at: datetime
) -> list[OfficeSpan]:
    if institution is None:
        return []
    return OfficeSpanResolver(simulation).resolve(institution, at)


class PrevVotesFinder:
    @classmethod
    def _get_prev_votes(
        cls, simulation: Simulation, submodel_type: SubmodelType
    ) -> dict[str, int]:
        latest_results = (
            SimulationSubmodelLogEntry.objects.filter(
                submodel_type=submodel_type, log_entry__simulation=simulation
            )
            .order_by("-log_entry__step_no")
            .first()
        )
        if latest_results is not None:
            return latest_results.additional_info.votes
        return {}


class GovernmentDbAdapter(GovernmentAdapter[int], PrevVotesFinder):
    def convert(
        self,
        simulation_id: int,
        *,
        step_no: int | None = None,
        valid_at: datetime | None = None,
        **kwargs: Any,
    ) -> Government:
        simulation, at, step = _load_context(simulation_id, step_no, valid_at)
        ministers, network = self._build_cabinet(simulation, at, step)
        return Government(
            pact=simulation.user_settings.legislative_path_probability,
            alpha=simulation.social_influence_susceptibility,
            gamma=simulation.office_retention_sensitivity,
            epsilon=simulation.user_settings.abstention_threshold,
            ministers=ministers,
            network=network,
            previous_votes=self._get_prev_votes(simulation, SubmodelType.EXECUTIVE),
        )

    @staticmethod
    def _build_cabinet(
        simulation: Simulation, at: datetime, step: int
    ) -> tuple[list[Minister], dict[int, list[int]]]:
        inst_resolver = InstitutionResolver(simulation)
        resolved = inst_resolver.resolve(InstitutionBranch.EXECUTIVE, at)
        assert isinstance(resolved.payload, CabinetPayload)
        spans = _resolve_spans(simulation, resolved.institution, at)
        seats = PartySeatResolver(simulation).resolve(
            resolved.size,
            _resolve_chamber(inst_resolver, at),
            at,
            branch=InstitutionBranch.EXECUTIVE,
        )
        generator = AgentGenerator(simulation)
        ministers = generator.generate_ministers(
            resolved.size, spans, seats, resolved.payload, step_no=step
        )
        network = generator.build_minister_network(
            ministers, resolved.payload.connectivity_degree, step_no=step
        )
        return ministers, network


class ParliamentDbAdapter(ParliamentAdapter[int], PrevVotesFinder):
    def convert(
        self,
        simulation_id: int,
        *,
        step_no: int | None = None,
        valid_at: datetime | None = None,
        **kwargs: Any,
    ) -> Parliament:
        simulation, at, step = _load_context(simulation_id, step_no, valid_at)
        resolved = InstitutionResolver(simulation).resolve(
            InstitutionBranch.LEGISLATIVE, at
        )
        assert isinstance(resolved.payload, ChamberPayload)
        seats = PartySeatResolver(simulation).resolve(
            resolved.size,
            resolved.institution,
            at,
            branch=InstitutionBranch.LEGISLATIVE,
        )
        mps = AgentGenerator(simulation).generate_mps(
            seats, resolved.payload, step_no=step
        )
        return Parliament(
            mps=mps,
            n_party=len(seats),
            n_sits=[seat.seats for seat in seats],
            alpha=simulation.social_influence_susceptibility,
            epsilon=simulation.user_settings.abstention_threshold,
            gamma=simulation.office_retention_sensitivity,
            prev_votes=self._get_prev_votes(simulation, SubmodelType.LEGISLATIVE),
        )


class CouncilDbAdapter(CouncilAdapter[int], PrevVotesFinder):
    def convert(
        self,
        simulation_id: int,
        *,
        step_no: int | None = None,
        valid_at: datetime | None = None,
        **kwargs: Any,
    ) -> Council:
        simulation, at, step = _load_context(simulation_id, step_no, valid_at)
        judges, network = self._build_court(simulation, at, step)
        return Council(
            judges=judges,
            alpha=simulation.social_influence_susceptibility,
            epsilon=simulation.user_settings.abstention_threshold,
            gamma=simulation.office_retention_sensitivity,
            network=network,
            prev_votes=self._get_prev_votes(simulation, SubmodelType.JUDICIARY),
        )

    @staticmethod
    def _build_court(
        simulation: Simulation, at: datetime, step: int
    ) -> tuple[list[Judge], dict[int, list[int]]]:
        inst_resolver = InstitutionResolver(simulation)
        resolved = inst_resolver.resolve(InstitutionBranch.JUDICIARY, at)
        assert isinstance(resolved.payload, CourtPayload)
        spans = _resolve_spans(simulation, resolved.institution, at)
        seats = PartySeatResolver(simulation).resolve(
            resolved.size,
            _resolve_chamber(inst_resolver, at),
            at,
            branch=InstitutionBranch.JUDICIARY,
        )
        generator = AgentGenerator(simulation)
        judges = generator.generate_judges(
            resolved.size, spans, seats, resolved.payload, step_no=step
        )
        return judges, generator.build_court_network(judges)
