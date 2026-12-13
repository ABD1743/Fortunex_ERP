from __future__ import annotations

from rest_framework import serializers

SEVERITY_CHOICES = [("ERROR", "Error"), ("WARNING", "Warning")]


class RuleSerializer(serializers.Serializer):
    subject = serializers.CharField()
    code = serializers.CharField()
    severity = serializers.ChoiceField(choices=SEVERITY_CHOICES)
    description = serializers.CharField()
    locked = serializers.BooleanField()
    default_params = serializers.DictField()
    enabled = serializers.BooleanField()
    params = serializers.DictField()
    note = serializers.CharField(allow_blank=True)


class RuleSettingUpdateSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    params = serializers.DictField(required=False, default=dict)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
