"""Factory functions for resolving the active step timestamp generator."""

from importlib import import_module
from typing import Any

from django.conf import settings
from pydantic import BaseModel

from common.models import Simulation

from ._base import StepTimestampGenerator


def _resolve_kwargs(simulation: Simulation) -> dict[str, Any]:
    raw = simulation.timestamp_generator_kwargs
    if raw is None:
        return {}
    if isinstance(raw, BaseModel):
        return raw.model_dump()
    return raw


def get_step_timestamp_generator(
    simulation: Simulation, start_step: int | None = None
) -> StepTimestampGenerator:
    """Instantiate the step timestamp generator configured for a simulation.

    Uses ``simulation.timestamp_generator`` when set, falling back to
    ``settings.STEP_TIMESTAMP_GENERATOR``, and forwards any configured
    ``simulation.timestamp_generator_kwargs`` to the generator constructor.

    :param simulation: Simulation instance passed to the generator.
    :param start_step: 1-based step number for the first yielded timestamp.
        Defaults to ``None``, letting the generator pick its default.
    :returns: A generator instance conforming to ``StepTimestampGenerator``.
    """
    fqcn = simulation.timestamp_generator or getattr(
        settings, "STEP_TIMESTAMP_GENERATOR"
    )
    module_name, class_name = fqcn.rsplit(".", 1)
    module = import_module(module_name)
    cls = getattr(module, class_name)
    return cls(simulation, start_step=start_step, **_resolve_kwargs(simulation))
