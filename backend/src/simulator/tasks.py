"""Celery tasks orchestrating simulation step persistence and execution."""

import asyncio
from datetime import UTC, datetime
import importlib

from asgiref.sync import async_to_sync
from celery import chain, shared_task
from channels.layers import get_channel_layer
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from common.dto import SimulationStepResult, StepFinishedEvent, StepStartPayload
from common.models import Simulation, SimulationStep
from .adapters import AdapterFactory
from .timestamps import get_step_timestamp_generator

_FIRST_STEP_INDEX = 0
_FIRST_STEP_NO = 1


def _parse_step_valid_at(data: dict | None) -> datetime | None:
    if not data:
        return None
    payload = StepStartPayload.model_validate(data)
    if payload.valid_at is None:
        return None
    if settings.USE_TZ and timezone.is_naive(payload.valid_at):
        return timezone.make_aware(payload.valid_at, UTC)
    return payload.valid_at


def _apply_initial_start_date(
    simulation: Simulation, valid_at: datetime | None
) -> None:
    if simulation.current_step != _FIRST_STEP_INDEX or valid_at is None:
        return
    if SimulationStep.objects.filter(
        simulation=simulation, step_no=_FIRST_STEP_NO
    ).exists():
        return
    simulation.simulation_start_date = valid_at.date()
    simulation.save(update_fields=["simulation_start_date"])


def _remaining_steps(simulation: Simulation, requested: int) -> int:
    if simulation.step_count is None:
        return requested
    return min(requested, max(0, simulation.step_count - simulation.current_step))


def _ensure_step(
    simulation: Simulation,
    step_no: int,
    simulation_timestamp: datetime,
) -> SimulationStep:
    step, _ = SimulationStep.objects.get_or_create(
        simulation=simulation,
        step_no=step_no,
        defaults={"simulation_timestamp": simulation_timestamp},
    )
    return step


def _create_steps(
    simulation: Simulation, step_count: int, initial_ts: datetime | None
) -> list[SimulationStep]:
    step_count = _remaining_steps(simulation, step_count)
    if step_count <= 0:
        return []
    next_step = simulation.current_step + 1
    steps: list[SimulationStep] = []
    if simulation.current_step == _FIRST_STEP_INDEX and initial_ts is not None:
        steps.append(_ensure_step(simulation, next_step, initial_ts))
        next_step += 1
        step_count -= 1
    if step_count <= 0:
        return steps
    timestamps = get_step_timestamp_generator(simulation, start_step=next_step)
    steps.extend(
        _ensure_step(simulation, step_no, ts)
        for step_no, ts in zip(range(next_step, next_step + step_count), timestamps)
    )
    return steps


def _prepare_simulation_steps(
    simulation_id: int, step_count: int, initial_ts: datetime | None
) -> list[SimulationStep]:
    with transaction.atomic():
        simulation = Simulation.objects.select_for_update().get(pk=simulation_id)
        _apply_initial_start_date(simulation, initial_ts)
        return _create_steps(simulation, step_count, initial_ts)


def _build_step_workflow(
    channel_name: str,
    simulation_id: int,
    step_no: int,
    simulation_timestamp: datetime,
):
    step_input = SimulationStepResult(
        step_no=step_no,
        simulation_id=simulation_id,
        simulation_timestamp=simulation_timestamp,
        results=[],
    ).model_dump(mode="json", by_alias=True)
    return chain(
        executive_submodel.s(step_input),
        decide_and_dispatch.s(channel_name),
    )


def send_sync(layer, channel_name, data):
    """Send an event dictionary to a Channels layer from sync or async code.

    :param layer: Django Channels layer instance.
    :param channel_name: Destination channel identifier.
    :param data: JSON-serializable event payload.
    :returns: Scheduled ``asyncio.Task`` when called inside a running loop,
        otherwise ``None``.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        send = async_to_sync(layer.send)
        send(channel_name, data)
    else:
        return loop.create_task(layer.send(channel_name, data))


def get_adapter_factory() -> AdapterFactory:
    """Instantiate the adapter factory configured by ``settings.ADAPTER_FACTORY``.

    :returns: An :class:`AdapterFactory` instance.
    """
    fqcn = getattr(settings, "ADAPTER_FACTORY")
    last_dot_idx = fqcn.rindex(".")
    module_name = fqcn[:last_dot_idx]
    class_name = fqcn[last_dot_idx + 1 :]
    module = importlib.import_module(module_name)
    cls = getattr(module, class_name)
    return cls()


@shared_task(pydantic=True)
def send_result_to_channel(step_result: SimulationStepResult, channel_name: str):
    """Emit a ``step.finished`` event carrying ``step_result`` to a channel.

    :param step_result: Completed step results DTO.
    :param channel_name: WebSocket consumer channel name.
    :returns: Result of :func:`send_sync`.
    """
    layer = get_channel_layer()
    finished_event = StepFinishedEvent(payload=step_result)
    serialized_event = finished_event.model_dump(mode="json", by_alias=True)
    send_sync(layer, channel_name, serialized_event)


@shared_task(pydantic=True)
def subsequent_submodel(step_result: SimulationStepResult):
    """Execute the follow-up parliament or court submodel for an approved step.

    :param step_result: Step payload containing the executive submodel outcome.
    :returns: Serialized :class:`SimulationStepResult` with the follow-up result
        appended.
    """
    path = step_result.results[0].path
    factory = get_adapter_factory()
    adapter = (
        factory.new_council_adapter()
        if path == "decree"
        else factory.new_parliament_adapter()
    )
    submodel = adapter.convert(step_result.simulation_id, step_no=step_result.step_no)
    step_result.results.append(submodel.step())
    return step_result.model_dump(mode="json", by_alias=True)


@shared_task(bind=True, pydantic=True)
def decide_and_dispatch(self, step_result: SimulationStepResult, channel_name: str):
    """Branch the Celery canvas after the executive submodel decision.

    Replaces itself in the canvas with either ``subsequent_submodel ->
    send_result_to_channel`` when approved, or ``send_result_to_channel`` alone
    when rejected.

    :param step_result: Result of the executive submodel step.
    :param channel_name: WebSocket consumer channel listening for completion.
    :returns: Result of replacing the current task with the chosen workflow.
    """
    previous_step_result_json = step_result.model_dump(mode="json", by_alias=True)
    if step_result.results[-1].approved:
        workflow = chain(
            subsequent_submodel.s(previous_step_result_json),
            send_result_to_channel.s(channel_name),
        )
    else:
        workflow = send_result_to_channel.s(previous_step_result_json, channel_name)
    return self.replace(workflow)


@shared_task(pydantic=True)
def executive_submodel(step_result: SimulationStepResult):
    """Run the executive cabinet submodel for the given simulation step.

    :param step_result: Step input DTO identifying ``simulation_id`` and
        ``step_no``.
    :returns: Serialized :class:`SimulationStepResult` with the cabinet decision
        appended.
    """
    factory = get_adapter_factory()
    gov = factory.new_government_adapter().convert(
        step_result.simulation_id, step_no=step_result.step_no
    )
    step_result.results.append(gov.step())
    return step_result.model_dump(mode="json", by_alias=True)


@shared_task(pydantic=True)
def run_simulation(
    channel_name: str, simulation_id: int, step_count: int = 1, data=None
):
    """Persist requested simulation steps and dispatch their execution chain.

    .. note::
        Steps are committed inside an atomic transaction before scheduling the
        Celery chain so worker tasks always resolve a persisted
        :class:`SimulationStep` from the database.

    :param channel_name: WebSocket consumer channel receiving step events.
    :param simulation_id: Target simulation primary key.
    :param step_count: Number of consecutive steps to schedule. Defaults to
        ``1``.
    :param data: Optional WebSocket start payload (e.g., ``validAt`` override
        for step 1). Defaults to ``None``.
    :raises ValidationError: If ``data`` contains an invalid ``validAt`` value.
    """
    initial_ts = _parse_step_valid_at(data)
    steps = _prepare_simulation_steps(int(simulation_id), step_count, initial_ts)
    workflows = [
        _build_step_workflow(
            channel_name, int(simulation_id), step.step_no, step.simulation_timestamp
        )
        for step in steps
    ]
    if workflows:
        chain(*workflows).apply_async()
