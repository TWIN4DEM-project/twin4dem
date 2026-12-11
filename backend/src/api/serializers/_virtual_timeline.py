from rest_framework.validators import UniqueTogetherValidator

from common.models import VirtualTimeline

from ._base import LCCModelSerializer
from ._country import AllowedUserSettingsField


class VirtualTimelineSerializer(LCCModelSerializer):
    user_settings = AllowedUserSettingsField()

    class Meta:
        model = VirtualTimeline
        fields = ["id", "label", "user_settings"]
        extra_kwargs = {"label": {"required": True}}
        validators = [
            UniqueTogetherValidator(
                queryset=VirtualTimeline.objects.all(),
                fields=["user_settings", "label"],
                message="A timeline with this label already exists in these settings.",
            )
        ]
