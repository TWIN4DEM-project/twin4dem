from importlib import import_module

from django.conf import settings

from common.models import Simulation

from ._base import StepTimestampGenerator


def get_step_timestamp_generator(
    simulation: Simulation, start_step: int | None = None
) -> StepTimestampGenerator:
    """Instantiate the configured step timestamp generator.

    Resolves the dotted class path from ``settings.STEP_TIMESTAMP_GENERATOR``
    so the timestamping strategy can be swapped without modifying callers.

    :param simulation: Simulation instance passed to the generator.
    :param start_step: 1-based step number for the first yielded timestamp.
        Defaults to ``None``, letting the generator pick its default.
    :returns: A generator instance conforming to ``StepTimestampGenerator``.
    """
    fqcn = getattr(settings, "STEP_TIMESTAMP_GENERATOR")
    module_name, class_name = fqcn.rsplit(".", 1)
    module = import_module(module_name)
    cls = getattr(module, class_name)
    return cls(simulation, start_step=start_step)
