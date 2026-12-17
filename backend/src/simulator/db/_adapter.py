"""Database adapters converting persisted simulation steps into submodels."""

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
    SimulationStep,
    SimulationSubmodelLogEntry,
    SubmodelType,
)
from simulator.adapters import CouncilAdapter, GovernmentAdapter, ParliamentAdapter
from simulator.db._generators import AgentGenerator
from simulator.db._resolvers import (
    InstitutionResolver,
    OfficeSpanResolver,
    PartySeatResolver,
    ResolvedInstitution,
    SeatAssignment,
)
from simulator.executive import Government, Minister
from simulator.judiciary import Council, Judge
from simulator.legislative import Parliament


class TemporalContextMixin:
    """Resolve temporal simulation context from persisted ``SimulationStep`` rows."""

    @classmethod
    def _load_context(
        cls, simulation_id: int, step_no: int | None
    ) -> tuple[Simulation, datetime, int]:
        step = cls._load_step(simulation_id, step_no)
        return step.simulation, step.simulation_timestamp, step.step_no

    @classmethod
    def _load_step(cls, simulation_id: int, step_no: int | None) -> SimulationStep:
        qs = SimulationStep.objects.select_related(
            "simulation__user_settings",
            "simulation__timeline",
            "simulation__country",
        )
        if step_no is not None:
            return qs.get(simulation_id=simulation_id, step_no=step_no)
        step = qs.filter(simulation_id=simulation_id).order_by("-step_no").first()
        if step is None:
            raise SimulationStep.DoesNotExist(
                f"No SimulationStep found for simulation {simulation_id}."
            )
        return step

    @classmethod
    def _resolve_chamber(
        cls, resolver: InstitutionResolver, at: datetime
    ) -> Institution | None:
        try:
            return resolver.resolve(InstitutionBranch.LEGISLATIVE, at).institution
        except ValueError:
            return None

    @classmethod
    def _resolve_spans(
        cls, simulation: Simulation, institution: Institution | None, at: datetime
    ) -> list[OfficeSpan]:
        if institution is None:
            return []
        return OfficeSpanResolver(simulation).resolve(institution, at)

    @classmethod
    def _resolve_officeholder_branch(
        cls, simulation: Simulation, branch: InstitutionBranch, at: datetime
    ) -> tuple[
        ResolvedInstitution, list[OfficeSpan], list[SeatAssignment], AgentGenerator
    ]:
        inst_resolver = InstitutionResolver(simulation)
        resolved = inst_resolver.resolve(branch, at)
        spans = cls._resolve_spans(simulation, resolved.institution, at)
        seats = PartySeatResolver(simulation).resolve(
            resolved.size,
            cls._resolve_chamber(inst_resolver, at),
            at,
            branch=branch,
        )
        return resolved, spans, seats, AgentGenerator(simulation)


class PrevVotesFinder:
    """Look up the most recent recorded votes for a submodel."""

    @classmethod
    def _get_prev_votes(
        cls, simulation: Simulation, submodel_type: SubmodelType
    ) -> dict[str, int]:
        latest_results = (
            SimulationSubmodelLogEntry.objects.filter(
                submodel_type=submodel_type, log_entry__step__simulation=simulation
            )
            .order_by("-log_entry__step__step_no")
            .first()
        )
        if latest_results is not None:
            return latest_results.additional_info.votes
        return {}


class GovernmentDbAdapter(
    GovernmentAdapter[int], PrevVotesFinder, TemporalContextMixin
):
    """Build an executive :class:`Government` submodel from a simulation step."""

    def convert(
        self,
        simulation_id: int,
        *,
        step_no: int | None = None,
        **kwargs: Any,
    ) -> Government:
        """Instantiate ``Government`` using the resolved step timestamp.

        :param simulation_id: Target simulation primary key.
        :param step_no: Optional 1-based step number; defaults to the latest
            persisted ``SimulationStep`` when ``None``.
        :returns: Configured :class:`Government` submodel.
        :raises SimulationStep.DoesNotExist: If no matching ``SimulationStep``
            exists in the database.
        """
        simulation, at, step = self._load_context(simulation_id, step_no)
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

    @classmethod
    def _build_cabinet(
        cls, simulation: Simulation, at: datetime, step: int
    ) -> tuple[list[Minister], dict[int, list[int]]]:
        resolved, spans, seats, generator = cls._resolve_officeholder_branch(
            simulation, InstitutionBranch.EXECUTIVE, at
        )
        assert isinstance(resolved.payload, CabinetPayload)
        ministers = generator.generate_ministers(
            resolved.size, spans, seats, resolved.payload, step_no=step
        )
        network = generator.build_minister_network(
            ministers, resolved.payload.connectivity_degree, step_no=step
        )
        return ministers, network


class ParliamentDbAdapter(
    ParliamentAdapter[int], PrevVotesFinder, TemporalContextMixin
):
    """Build a legislative :class:`Parliament` submodel from a simulation step."""

    def convert(
        self,
        simulation_id: int,
        *,
        step_no: int | None = None,
        **kwargs: Any,
    ) -> Parliament:
        """Instantiate ``Parliament`` using the resolved step timestamp.

        :param simulation_id: Target simulation primary key.
        :param step_no: Optional 1-based step number; defaults to the latest
            persisted ``SimulationStep`` when ``None``.
        :returns: Configured :class:`Parliament` submodel.
        :raises SimulationStep.DoesNotExist: If no matching ``SimulationStep``
            exists in the database.
        """
        simulation, at, step = self._load_context(simulation_id, step_no)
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


class CouncilDbAdapter(CouncilAdapter[int], PrevVotesFinder, TemporalContextMixin):
    """Build a judiciary :class:`Council` submodel from a simulation step."""

    def convert(
        self,
        simulation_id: int,
        *,
        step_no: int | None = None,
        **kwargs: Any,
    ) -> Council:
        """Instantiate ``Council`` using the resolved step timestamp.

        :param simulation_id: Target simulation primary key.
        :param step_no: Optional 1-based step number; defaults to the latest
            persisted ``SimulationStep`` when ``None``.
        :returns: Configured :class:`Council` submodel.
        :raises SimulationStep.DoesNotExist: If no matching ``SimulationStep``
            exists in the database.
        """
        simulation, at, step = self._load_context(simulation_id, step_no)
        judges, network = self._build_court(simulation, at, step)
        return Council(
            judges=judges,
            alpha=simulation.social_influence_susceptibility,
            epsilon=simulation.user_settings.abstention_threshold,
            gamma=simulation.office_retention_sensitivity,
            network=network,
            prev_votes=self._get_prev_votes(simulation, SubmodelType.JUDICIARY),
        )

    @classmethod
    def _build_court(
        cls, simulation: Simulation, at: datetime, step: int
    ) -> tuple[list[Judge], dict[int, list[int]]]:
        resolved, spans, seats, generator = cls._resolve_officeholder_branch(
            simulation, InstitutionBranch.JUDICIARY, at
        )
        assert isinstance(resolved.payload, CourtPayload)
        judges = generator.generate_judges(
            resolved.size, spans, seats, resolved.payload, step_no=step
        )
        return judges, generator.build_court_network(judges)
