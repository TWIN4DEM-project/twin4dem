import random
from collections import Counter
from collections.abc import Iterable
from datetime import datetime
from typing import Any, TypeVar

from django.db import models

from common.models import (
    CabinetPayload,
    Institution,
    Simulation,
    SimulationInstitution,
    PartyPositionType,
    party_position_at,
    MemberOfParliament,
    Judge as JudgeModel,
    MPBelief,
    JudgeBelief,
    SimulationSubmodelLogEntry,
    SubmodelType,
    InstitutionBranch,
)
from simulator.adapters import (
    GovernmentAdapter,
    AgentAdapter,
    ParliamentAdapter,
    CouncilAdapter,
)
from simulator.db._generators import AgentGenerator
from simulator.db._resolvers import (
    InstitutionResolver,
    OfficeSpanResolver,
    PartySeatResolver,
)
from simulator.executive import Government, Minister
from simulator.judiciary import Council, Judge
from simulator.legislative import Parliament, MP
from simulator.common import AgentBelief, Weights


def _random_gauss(
    center: float, spread: float = 1.0, lo: float = 0.0, hi: float = 1.0
) -> float:
    while not (lo <= (x := random.gauss(center, spread)) <= hi):
        continue
    return x


def _random_frequency(center: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return hi if random.random() < center else lo


def _effective(override: float | None, default: float) -> float:
    """An institution's probability override, or the user settings default."""
    return default if override is None else override


TBelief = TypeVar("TBelief", bound=models.Model)


class RelatedInstitutionFinder:
    @classmethod
    def _find_institution(
        cls, simulation: Simulation, branch: InstitutionBranch
    ) -> SimulationInstitution | None:
        return (
            simulation.institutions.filter(
                institution__kind__branch=branch,
            )
            .select_related("institution")
            .first()
        )

    @classmethod
    def _get_institution(
        cls, simulation: Simulation, branch: InstitutionBranch
    ) -> SimulationInstitution:
        result = cls._find_institution(simulation, branch)
        if result is None:
            raise ValueError(f"there is no {branch} in simulation {simulation.id}")
        return result


class PartyPositionFinder(RelatedInstitutionFinder):
    @classmethod
    def _get_party_positions(
        cls, simulation: Simulation, party_ids: Iterable[int]
    ) -> dict[int, str]:
        """
        The position (majority, opposition, independent) of each party in the
        simulation's chamber at the simulated point in time. Parties without a
        position there, or simulations without a chamber, count as independent.
        """
        party_ids = set(party_ids)
        chamber = cls._find_institution(simulation, InstitutionBranch.LEGISLATIVE)
        if chamber is None:
            return {party_id: PartyPositionType.INDEPENDENT for party_id in party_ids}
        result = {}
        for party_id in party_ids:
            party_position = party_position_at(
                party_id, chamber.institution, simulation.timeline, simulation.valid_at
            )
            result[party_id] = (
                party_position.position
                if party_position is not None
                else PartyPositionType.INDEPENDENT
            )
        return result


class StepBeliefsFinder:
    @staticmethod
    def _get_beliefs_for_step(
        belief_model: type[TBelief],
        simulation_id: int,
        step_no: int | None,
    ) -> dict[int, TBelief]:
        if step_no is None:
            return {}
        return {
            belief.agent_id: belief
            for belief in belief_model.objects.filter(
                unit__batch__simulation_id=simulation_id,
                unit__step_no=step_no,
            ).select_related("agent", "unit")
        }


class PrevVotesFinder:
    @classmethod
    def _get_prev_votes(
        cls, simulation: Simulation, submodel_type: SubmodelType
    ) -> dict[str, int]:
        previous_submodel_log_entries = SimulationSubmodelLogEntry.objects.filter(
            submodel_type=submodel_type, log_entry__simulation=simulation
        ).order_by("-log_entry__step_no")
        latest_results = previous_submodel_log_entries.first()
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
        simulation = Simulation.objects.select_related(
            "user_settings", "timeline", "country"
        ).get(pk=simulation_id)
        at = simulation.valid_at if valid_at is None else valid_at
        step = 0 if step_no is None else step_no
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
    def _resolve_chamber(
        resolver: InstitutionResolver, at: datetime
    ) -> Institution | None:
        try:
            return resolver.resolve(InstitutionBranch.LEGISLATIVE, at).institution
        except ValueError:
            return None

    @staticmethod
    def _build_cabinet(
        simulation: Simulation, at: datetime, step: int
    ) -> tuple[list[Minister], dict[int, list[int]]]:
        inst_resolver = InstitutionResolver(simulation)
        resolved = inst_resolver.resolve(InstitutionBranch.EXECUTIVE, at)
        assert isinstance(resolved.payload, CabinetPayload)
        spans = []
        if resolved.institution is not None:
            span_resolver = OfficeSpanResolver(simulation)
            spans = span_resolver.resolve(resolved.institution, at)
        seats = PartySeatResolver(simulation).resolve(
            resolved.size,
            GovernmentDbAdapter._resolve_chamber(inst_resolver, at),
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


class MPDbAdapter(AgentAdapter[MemberOfParliament, MP]):
    def __init__(
        self,
        majority_prob_for: float,
        opposition_prob_for: float,
        beliefs_for_step: dict[int, MPBelief] | None = None,
    ):
        self._majority_for = majority_prob_for
        self._opposition_for = opposition_prob_for
        self._beliefs_for_step = beliefs_for_step or {}

    def convert(self, mp: MemberOfParliament) -> MP:
        step_belief = self._beliefs_for_step.get(mp.id)
        return MP(
            id=mp.id,
            T_i="mp",
            P_i=mp.party.label,
            W=Weights(mp.weights),
            is_head=mp.is_head,
            S_i=0,
            belief=AgentBelief(
                o_i=(
                    step_belief.personal_opinion
                    if step_belief is not None
                    else mp.personal_opinion
                ),
                o_sup1=(
                    step_belief.appointing_group_opinion
                    if step_belief is not None
                    else mp.appointing_group_opinion
                ),
                o_sup2=(
                    step_belief.supporting_group_opinion
                    if step_belief is not None
                    else mp.supporting_group_opinion
                ),
            ),
        )


class ParliamentDbAdapter(
    ParliamentAdapter[int],
    RelatedInstitutionFinder,
    PrevVotesFinder,
    StepBeliefsFinder,
):

    def convert(self, simulation_id: int, **kwargs: Any) -> Parliament:
        value = Simulation.objects.select_related("user_settings").get(pk=simulation_id)
        step_no = kwargs.get("step_no")
        beliefs_for_step = self._get_beliefs_for_step(MPBelief, simulation_id, step_no)
        chamber = self._get_institution(value, InstitutionBranch.LEGISLATIVE)
        chamber_members = list(
            chamber.members.all().select_related("party").order_by("id")
        )
        payload = chamber.institution.get_payload()
        mp_adapter = MPDbAdapter(
            _effective(
                payload.majority_probability_for,
                value.user_settings.parliament_majority_probability_for,
            ),
            _effective(
                payload.opposition_probability_for,
                value.user_settings.parliament_opposition_probability_for,
            ),
            beliefs_for_step=beliefs_for_step,
        )
        mps = list(map(mp_adapter.convert, chamber_members))
        previous_votes = self._get_prev_votes(value, SubmodelType.LEGISLATIVE)
        # seats per party, in the order the parties first appear among the MPs
        seats = Counter(mp.party_id for mp in chamber_members)
        return Parliament(
            mps=mps,
            n_party=len(seats),
            n_sits=list(seats.values()),
            alpha=value.social_influence_susceptibility,
            epsilon=value.user_settings.abstention_threshold,
            gamma=value.office_retention_sensitivity,
            prev_votes=previous_votes,
        )


class JudgeDbAdapter(AgentAdapter[JudgeModel, Judge]):
    def __init__(
        self,
        probability_for: float,
        beliefs_for_step: dict[int, JudgeBelief] | None = None,
        party_positions: dict[int, str] | None = None,
    ):
        self._p = probability_for
        self._beliefs_for_step = beliefs_for_step or {}
        self._party_positions = party_positions or {}

    def convert(self, judge: JudgeModel) -> Judge:
        step_belief = self._beliefs_for_step.get(judge.id)
        return Judge(
            id=judge.id,
            is_president=judge.is_president,
            T_i="judge",
            P_i=self._party_positions.get(
                judge.party_id, PartyPositionType.INDEPENDENT
            ),
            S_i=judge.influence,
            W=Weights(judge.weights),
            belief=AgentBelief(
                o_i=(
                    step_belief.personal_opinion
                    if step_belief is not None
                    else judge.personal_opinion
                ),
                o_sup1=(
                    step_belief.appointing_group_opinion
                    if step_belief is not None
                    else judge.appointing_group_opinion
                ),
                o_sup2=(
                    step_belief.supporting_group_opinion
                    if step_belief is not None
                    else judge.supporting_group_opinion
                ),
            ),
        )


class CouncilDbAdapter(
    CouncilAdapter[int],
    PartyPositionFinder,
    PrevVotesFinder,
    StepBeliefsFinder,
):
    @staticmethod
    def _build_network(judges: list[JudgeModel]) -> dict[int, list[int]]:
        return {to.id: [fro.id for fro in to.neighbours_in.all()] for to in judges}

    def convert(self, simulation_id: int, **kwargs: Any) -> Council:
        value = Simulation.objects.select_related("user_settings", "timeline").get(
            pk=simulation_id
        )
        step_no = kwargs.get("step_no")
        beliefs_for_step = self._get_beliefs_for_step(
            JudgeBelief, simulation_id, step_no
        )
        court = self._get_institution(value, InstitutionBranch.JUDICIARY)
        court_judges = list(court.judges.all().prefetch_related("neighbours_in"))
        judge_adapter = JudgeDbAdapter(
            _effective(
                court.institution.get_payload().probability_for,
                value.user_settings.court_probability_for,
            ),
            beliefs_for_step=beliefs_for_step,
            party_positions=self._get_party_positions(
                value, (judge.party_id for judge in court_judges)
            ),
        )
        prev_votes = self._get_prev_votes(value, SubmodelType.JUDICIARY)
        return Council(
            judges=list(map(judge_adapter.convert, court_judges)),
            alpha=value.social_influence_susceptibility,
            epsilon=value.user_settings.abstention_threshold,
            gamma=value.office_retention_sensitivity,
            network=self._build_network(court_judges),
            prev_votes=prev_votes,
        )
