"""Factory function for resolving the active step timestamp generator."""

from importlib import import_module

from django.conf import settings

from common.models import Simulation

from ._base import StepTimestampGenerator


def get_step_timestamp_generator(
    simulation: Simulation, start_step: int | None = None
) -> StepTimestampGenerator:
    """Instantiate the step timestamp generator configured for a simulation.

    Uses ``simulation.timestamp_generator`` when set, falling back to
    ``settings.STEP_TIMESTAMP_GENERATOR`` so the strategy can be swapped per
    simulation or globally without modifying callers.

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
    return cls(simulation, start_step=start_step)
