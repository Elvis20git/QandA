# reports/serializers.py
from rest_framework import serializers


class SummarySerializer(serializers.Serializer):
    open = serializers.IntegerField()
    answered_pending_close = serializers.IntegerField()
    overdue = serializers.IntegerField()
    sla_hit_pct = serializers.FloatField(allow_null=True)
    median_ttr_days = serializers.FloatField(allow_null=True)
    unassigned = serializers.IntegerField()


class StatusByFolderRowSerializer(serializers.Serializer):
    folder = serializers.CharField()
    open = serializers.IntegerField()
    in_progress = serializers.IntegerField()
    answered = serializers.IntegerField()
    closed = serializers.IntegerField()


class TrendPointSerializer(serializers.Serializer):
    date = serializers.DateField()
    count = serializers.IntegerField()


class TrendPayloadSerializer(serializers.Serializer):
    created = TrendPointSerializer(many=True)
    responded = TrendPointSerializer(many=True)


class AgingSerializer(serializers.Serializer):
    # keys: 0_3, 4_7, 8_14, 15_30, gt_30
    buckets = serializers.DictField(child=serializers.IntegerField())


class WorkloadRowSerializer(serializers.Serializer):
    assignee = serializers.CharField()
    open = serializers.IntegerField()
    due_soon = serializers.IntegerField()


class SlaByCompanyRowSerializer(serializers.Serializer):
    company = serializers.CharField()
    sla = serializers.FloatField()


class VolumeByCompanyRowSerializer(serializers.Serializer):
    company = serializers.CharField()
    total = serializers.IntegerField()
