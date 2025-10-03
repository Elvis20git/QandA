from rest_framework import serializers
from .models import Company, CompanyContact, CompanyMember, CompanyStatusHistory


class CompanyContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompanyContact
        fields = ['id', 'name', 'email', 'phone']


class CompanyStatusHistorySerializer(serializers.ModelSerializer):
    changed_by_name = serializers.SerializerMethodField()
    changed_by_email = serializers.EmailField(source='changed_by.email', read_only=True)

    class Meta:
        model = CompanyStatusHistory
        fields = [
            'id',
            'old_status',
            'new_status',
            'reason',
            'changed_by',
            'changed_by_name',
            'changed_by_email',
            'created_at',
            'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_changed_by_name(self, obj):
        if obj.changed_by:
            return obj.changed_by.get_full_name() or obj.changed_by.username
        return None


class CompanySerializer(serializers.ModelSerializer):
    contacts = CompanyContactSerializer(many=True, required=False)
    status_history = CompanyStatusHistorySerializer(many=True, read_only=True)

    class Meta:
        model = Company
        fields = ['id', 'name', 'status', 'notes', 'access_date', 'contacts', 'status_history']

    def create(self, validated_data):
        contacts = validated_data.pop('contacts', [])
        company = Company.objects.create(**validated_data)
        for c in contacts:
            CompanyContact.objects.create(company=company, **c)
        return company


class CompanyMemberSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompanyMember
        fields = ['id', 'company', 'user', 'role']


class CompanyDashboardSerializer(serializers.Serializer):
    header = serializers.DictField()
    folder_analysis = serializers.ListField(child=serializers.DictField())
    priority_analysis = serializers.ListField(child=serializers.DictField())