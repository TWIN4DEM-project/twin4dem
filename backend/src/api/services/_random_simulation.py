from common.models import Country, Simulation, UserSettings, VirtualTimeline


class RandomSimulationBuilder:
    """Create a simulation for a user settings context.

    Temporal institutions, officeholders, and party seats are resolved per
    step by the simulation engine rather than pre-populated at creation
    time.

    :param settings: Target user settings owning the new simulation.
    """

    def __init__(self, settings: UserSettings) -> None:
        self._user_settings = settings

    def create(self, serializer) -> Simulation:
        """Persist a simulation for the default country and timeline.

        :param serializer: Validated simulation serializer used to save.
        :returns: Newly created simulation instance.
        """
        return serializer.save(**self.context_kwargs())

    def context_kwargs(self) -> dict[str, object]:
        """Return default world-context keyword arguments for simulation creation.

        :returns: Mapping with ``user_settings``, ``country``, and ``timeline``.
        """
        return {
            "user_settings": self._user_settings,
            "country": self._get_country(),
            "timeline": self._get_timeline(),
        }

    def _get_country(self) -> Country:
        country = self._user_settings.default_country
        assert country is not None
        return country

    def _get_timeline(self) -> VirtualTimeline:
        timeline = self._user_settings.timelines.first()
        assert timeline is not None
        return timeline
