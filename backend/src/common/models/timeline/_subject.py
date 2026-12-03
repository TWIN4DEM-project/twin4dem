from datetime import datetime
from typing import NamedTuple, Self

from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django.db.models import Q, OuterRef, Subquery, F, OrderBy, Window, ForeignObjectRel
from django.db.models.functions import RowNumber

from ._timeline import VirtualTimeline


class TimeFrameSubjectSiblings(NamedTuple):
    subject_type: type
    fields: tuple[str, ...]
    filter: Q


class TimeFrameSubjectQuerySet(models.QuerySet):
    @staticmethod
    def _active_at_filter(at: datetime) -> Q:
        return (
            Q(time_frames__valid_from__isnull=True) | Q(time_frames__valid_from__lte=at)
        ) & (Q(time_frames__valid_to__isnull=True) | Q(time_frames__valid_to__gt=at))

    @staticmethod
    def _timeline_filter(timeline: VirtualTimeline) -> Q:
        return Q(time_frames__timelines=timeline) | Q(
            time_frames__timelines__isnull=True
        )

    @staticmethod
    def _order_by_recency() -> list[OrderBy]:
        return [F("most_recent").desc(nulls_first=True), F("pk").desc()]

    @classmethod
    def _active_filter(cls, timeline: VirtualTimeline | None, at: datetime | None) -> Q:
        q = Q()
        if at is not None:
            q &= cls._active_at_filter(at)
        if timeline is not None:
            q &= cls._timeline_filter(timeline)
        return q

    @property
    def _all_subjects(self) -> models.QuerySet["TimeFrameSubject"]:
        return self.model._base_manager.all()

    def _with_most_recent(self, timeline: VirtualTimeline | None) -> Self:
        """Annotate `latest_end`: NULL if any frame is open or there are no frames,
        otherwise the greatest valid_to."""
        own_time_frames = self._all_subjects.filter(pk=OuterRef("pk"))
        if timeline is not None:
            own_time_frames = own_time_frames.filter(self._timeline_filter(timeline))
        return self.annotate(
            most_recent=Subquery(
                own_time_frames.order_by(
                    F("time_frames__valid_to").desc(nulls_first=True)
                ).values("time_frames__valid_to")[:1]
            )
        )

    def active_on(self, timeline: VirtualTimeline | None, at: datetime) -> Self:
        """The subjects active on the timeline at ``at``.

        A subject without time frames is always active on all timelines.
        A ``None`` timeline matches frames on any timeline.
        """
        return self.filter(
            Q(time_frames__isnull=True) | self._active_filter(timeline, at)
        ).distinct()

    def by_recency(self, timeline: VirtualTimeline | None = None) -> Self:
        """All subjects, most recent first."""
        return self._with_most_recent(timeline).order_by(*self._order_by_recency())

    def most_recent(
        self,
        timeline: VirtualTimeline | None = None,
        per: tuple[str, ...] | None = None,
        *,
        per_timeline: bool = False,
    ) -> Self:
        """Keep only the most recent subject per group of siblings.

        Groups by ``model.sibling_fields`` unless ``per`` is given.
        An empty grouping keeps the single most recent subject overall.
        With ``per_timeline``, the frame's timeline link joins the grouping,
        keeping one subject per group per timeline; a subject whose frames
        have no timeline links forms the NULL-timeline group, i.e. the one
        applying to all timelines.
        """
        per = self.model.sibling_fields if per is None else per
        if per_timeline:
            per = per + ("time_frames__timelines",)
        queryset = self._with_most_recent(timeline)
        if timeline is not None:
            queryset = queryset.filter(
                Q(time_frames__isnull=True) | self._timeline_filter(timeline)
            )
        return queryset.annotate(
            recency_rank=Window(
                RowNumber(),
                partition_by=[F(field) for field in per] or None,
                order_by=self._order_by_recency(),
            )
        ).filter(recency_rank=1)


class TimeFrameSubject(models.Model):
    """A model that can occupy time frames.

    Concrete subclasses declare in ``sibling_fields`` which axes make two
    subjects conflict, implement ``sibling_time_frames`` with the manager of a
    frame model defined next to them, and provide the user settings for their
    global context. The frame models supply the ``time_frames`` reverse
    relation, so subjects add no timeframe fields and require no timeframe
    migration.
    """

    objects = TimeFrameSubjectQuerySet.as_manager()

    sibling_fields: tuple[str, ...] = ()

    class Meta:
        abstract = True

    @property
    def time_frames(self) -> models.Manager:
        """The subject's time frames, supplied by the concrete frame model."""
        raise NotImplementedError

    def _sibling_values(self, path: str) -> tuple[list, bool]:
        values = [self]
        opts = self._meta
        is_many = False
        parts = path.split("__")

        for idx, part in enumerate(parts):
            field = None
            attr_name = part

            if opts is not None:
                try:
                    field = opts.get_field(part)
                except FieldDoesNotExist:
                    field = None

            if isinstance(field, ForeignObjectRel):
                # use accessor name on foreign keys
                attr_name = field.get_accessor_name()

            # Optimization: on the final hop of a ForeignKey/OneToOne, read `<fk>_id`
            # instead of fetching the related model instance.
            if (
                idx == len(parts) - 1
                and field is not None
                and (field.many_to_one or field.one_to_one)
                and not isinstance(field, ForeignObjectRel)
            ):
                attr_name = str(field.attname)

            next_values = []
            for item in values:
                if item is None:
                    continue
                val = getattr(item, attr_name)
                if isinstance(val, models.Manager):
                    is_many = True
                    next_values.extend(val.all())
                elif val is not None:
                    next_values.append(val)

            # Deduplicate while preserving order if we fanned out
            if is_many:
                values = list(dict.fromkeys(next_values))
            else:
                values = next_values

            opts = None
            if field is not None and field.is_relation and field.related_model:
                opts = field.related_model._meta

        return values, is_many

    @property
    def sibling_values(self) -> TimeFrameSubjectSiblings:
        """The values that determine which subjects conflict with this one."""
        q = Q()
        for path in self.sibling_fields:
            values, is_many = self._sibling_values(path)
            if is_many:
                q &= Q(**{f"{path}__in": values})
            else:
                q &= Q(**{path: values[0] if values else None})

        return TimeFrameSubjectSiblings(type(self), self.sibling_fields, filter=q)

    def siblings(self) -> models.QuerySet:
        """The subjects that may not be active at the same time as self."""
        if not self.sibling_fields:
            return type(self).objects.none()
        siblings = type(self).objects.filter(self.sibling_values.filter)
        return siblings.exclude(pk=self.pk) if self.pk is not None else siblings

    def time_frame_label(self) -> str:
        """The subject's name in overlap error messages."""
        return f"'{self.label}'"

    def sibling_time_frames(self) -> models.QuerySet:
        """The time frames of this subject's siblings.

        Concrete subjects implement it with their frame model's manager.
        """
        raise NotImplementedError

    def frameless_sibling(self) -> "TimeFrameSubject | None":
        """A sibling without frames, which is active at all times."""
        siblings = self.siblings()
        with_frames = self.sibling_time_frames().values("subject_id")
        return siblings.exclude(pk__in=with_frames).first()

    def is_active(self, timeline: VirtualTimeline, at: datetime) -> bool:
        """Whether this subject is active on the timeline at ``at``."""
        return type(self).objects.active_on(timeline, at).filter(pk=self.pk).exists()
