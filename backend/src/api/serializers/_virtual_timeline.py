from common.models import VirtualTimeline

from ._base import LCCModelSerializer


class VirtualTimelineSerializer(LCCModelSerializer):
    class Meta:
        model = VirtualTimeline
        fields = ["id", "label", "user_settings"]
