# qa/serializers

from django.contrib.auth import get_user_model
from rest_framework import serializers

from organizations.models import Company
from .models import Question, Response, Reminder
from . import services  # <-- new

User = get_user_model()

# Accept common date inputs (plain date + typical ISO datetimes)
ISO_DATE_INPUTS = [
    "%Y-%m-%d",                 # 2025-09-07
    "%Y-%m-%dT%H:%M:%S.%fZ",    # 2025-09-07T10:20:30.123Z
    "%Y-%m-%dT%H:%M:%SZ",       # 2025-09-07T10:20:30Z
    "%Y-%m-%dT%H:%M:%S%z",      # 2025-09-07T10:20:30+02:00
    "%Y-%m-%dT%H:%M:%S",        # 2025-09-07T10:20:30
]

ISO_DATETIME_INPUTS = [
    "iso-8601",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
]

ALLOWED_RESPONSE_EXTS = {".pdf", ".xlsx", ".xls", ".doc", ".docx", ".csv", ".png", ".jpg", ".jpeg"}


class UserLiteSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "first_name", "last_name", "full_name")

    def get_full_name(self, obj):
        fn = (obj.first_name or "").strip()
        ln = (obj.last_name or "").strip()
        if fn or ln:
            return f"{fn} {ln}".strip()
        return (getattr(obj, "username", None)
                or getattr(obj, "email", None)
                or str(obj.pk))


class ResponseSerializer(serializers.ModelSerializer):
    # existing fields...
    question = serializers.PrimaryKeyRelatedField(read_only=True)
    responder = serializers.PrimaryKeyRelatedField(read_only=True)

    # extras for the UI
    attachment_file_url = serializers.SerializerMethodField()
    attachment_file_name = serializers.SerializerMethodField()
    attachment_file_size = serializers.SerializerMethodField()

    class Meta:
        model = Response
        fields = [
            "id", "question", "responder", "text",
            "attachment_url", "attachment_file", "attachment_file_url",
            "attachment_file_name", "attachment_file_size",
            "created_at",
        ]
        read_only_fields = ("created_at",)

    def get_attachment_file_url(self, obj):
        req = self.context.get("request")
        if obj.attachment_file and hasattr(obj.attachment_file, "url"):
            url = obj.attachment_file.url
            return req.build_absolute_uri(url) if req else url
        return None

    def get_attachment_file_name(self, obj):
        f = obj.attachment_file
        return getattr(getattr(f, "name", None), "split", lambda *a, **k: [None])("/")[-1] if f else None

    def get_attachment_file_size(self, obj):
        f = obj.attachment_file
        try:
            return f.size if f else None
        except Exception:
            return None

    def validate_attachment_file(self, f):
        if not f:
            return f
        import os
        ext = os.path.splitext(f.name)[1].lower()
        if ext not in ALLOWED_RESPONSE_EXTS:
            raise serializers.ValidationError(f"Unsupported file type: {ext}")
        # (Optional) size check
        max_mb = 25
        if getattr(f, "size", 0) > max_mb * 1024 * 1024:
            raise serializers.ValidationError(f"File too large (> {max_mb} MB)")
        return f

    def create(self, validated):
        """
        We don't use default create here; the view will call services.create_response()
        so this serializer is mainly for validation and representation.
        """
        raise NotImplementedError("Use the view action which calls services.create_response().")


class QuestionSerializer(serializers.ModelSerializer):
    response = ResponseSerializer(read_only=True)
    company_name = serializers.CharField(source="company.name", read_only=True)

    assigned_to_name = serializers.SerializerMethodField(read_only=True)
    assigned_to_detail = UserLiteSerializer(source="assigned_to", read_only=True)

    date_requested = serializers.DateField(required=True, allow_null=False, input_formats=ISO_DATE_INPUTS)
    response_due_date = serializers.DateField(required=False, allow_null=True, input_formats=ISO_DATE_INPUTS)
    date_responded = serializers.DateField(read_only=True)

    class Meta:
        model = Question
        fields = [
            "id",
            "company",
            "company_name",
            "folder",
            "text",
            "file_name_index",
            "priority",
            "submitted_by",
            "date_requested",
            "assigned_to",
            "assigned_to_name",
            "assigned_to_detail",
            "response_due_date",
            "status",
            "date_responded",
            "other_comments",
            "response",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ("created_at", "updated_at")

    def get_assigned_to_name(self, obj):
        u = getattr(obj, "assigned_to", None)
        if not u:
            return None
        fn = (getattr(u, "first_name", "") or "").strip()
        ln = (getattr(u, "last_name", "") or "").strip()
        if fn or ln:
            return f"{fn} {ln}".strip()
        return getattr(u, "username", None) or getattr(u, "email", None)

    def to_internal_value(self, data):
        if isinstance(data, dict):
            for key in ("response_due_date",):
                if data.get(key) == "":
                    data[key] = None
        return super().to_internal_value(data)

    def validate(self, attrs):
        date_req = attrs.get("date_requested") or getattr(self.instance, "date_requested", None)
        date_due = attrs.get("response_due_date")
        if date_req and date_due and date_due < date_req:
            raise serializers.ValidationError({"response_due_date": "Must be on or after date_requested."})
        return attrs

    def create(self, validated_data):
        """
        Create via service so we can auto-create "Questions/Responses" subfolders
        and attach the 'Questions' subfolder to the Question.
        """
        user = self.context["request"].user
        company = validated_data.pop("company")
        folder = validated_data.pop("folder")
        q = services.create_question(user=user, company=company, folder=folder, **validated_data)
        return q


class ReminderSerializer(serializers.ModelSerializer):
    remind_at = serializers.DateTimeField(input_formats=ISO_DATETIME_INPUTS)

    class Meta:
        model = Reminder
        fields = ["id", "question", "remind_at", "sent"]


class AssignSerializer(serializers.Serializer):
    assignee_id = serializers.UUIDField()










# from django.contrib.auth import get_user_model
# from rest_framework import serializers
#
# from organizations.models import Company
# from .models import Question, Response, Reminder
#
# User = get_user_model()
#
# # Accept common date inputs (plain date + typical ISO datetimes)
# ISO_DATE_INPUTS = [
#     "%Y-%m-%d",                 # 2025-09-07
#     "%Y-%m-%dT%H:%M:%S.%fZ",    # 2025-09-07T10:20:30.123Z
#     "%Y-%m-%dT%H:%M:%SZ",       # 2025-09-07T10:20:30Z
#     "%Y-%m-%dT%H:%M:%S%z",      # 2025-09-07T10:20:30+02:00
#     "%Y-%m-%dT%H:%M:%S",        # 2025-09-07T10:20:30
# ]
#
# ISO_DATETIME_INPUTS = [
#     "iso-8601",                 # DRF's parser for many ISO forms
#     "%Y-%m-%d %H:%M:%S",
#     "%Y-%m-%d %H:%M",
# ]
#
#
# class UserLiteSerializer(serializers.ModelSerializer):
#     full_name = serializers.SerializerMethodField()
#
#     class Meta:
#         model = User
#         fields = ("id", "first_name", "last_name", "full_name")
#
#     def get_full_name(self, obj):
#         fn = (obj.first_name or "").strip()
#         ln = (obj.last_name or "").strip()
#         if fn or ln:
#             return f"{fn} {ln}".strip()
#         # fallbacks if names are empty
#         return (getattr(obj, "username", None)
#                 or getattr(obj, "email", None)
#                 or str(obj.pk))
#
#
# class ResponseSerializer(serializers.ModelSerializer):
#     # Set by the view; read-only here.
#     question = serializers.PrimaryKeyRelatedField(read_only=True)
#     responder = serializers.PrimaryKeyRelatedField(read_only=True)
#
#     class Meta:
#         model = Response
#         fields = [
#             "id", "question", "responder", "text",
#             "attachment_url", "attachment_file", "created_at"
#         ]
#         read_only_fields = ("created_at",)
#
#
# class QuestionSerializer(serializers.ModelSerializer):
#     response = ResponseSerializer(read_only=True)
#     company_name = serializers.CharField(source="company.name", read_only=True)
#
#     # Read-friendly assignee info (ID remains for writes)
#     assigned_to_name = serializers.SerializerMethodField(read_only=True)
#     assigned_to_detail = UserLiteSerializer(source="assigned_to", read_only=True)
#
#     # Date handling: accept ISO inputs; empty strings → None
#     date_requested = serializers.DateField(
#         required=True, allow_null=False, input_formats=ISO_DATE_INPUTS
#     )
#     response_due_date = serializers.DateField(
#         required=False, allow_null=True, input_formats=ISO_DATE_INPUTS
#     )
#     # Server-controlled in your add_response action
#     date_responded = serializers.DateField(read_only=True)
#
#     class Meta:
#         model = Question
#         fields = [
#             "id",
#             "company",        # UUID for writes
#             "company_name",   # convenient read-only name
#             "folder",
#             "text",
#             "file_name_index",
#             "priority",
#             "submitted_by",
#             "date_requested",
#             "assigned_to",          # ID (write-friendly)
#             "assigned_to_name",     # "First Last" (read-only)
#             "assigned_to_detail",   # {id, first_name, last_name, full_name}
#             "response_due_date",
#             "status",
#             "date_responded",   # read-only
#             "other_comments",
#             "response",
#             "created_at",
#             "updated_at",
#         ]
#         read_only_fields = ("created_at", "updated_at")
#
#     def get_assigned_to_name(self, obj):
#         u = getattr(obj, "assigned_to", None)
#         if not u:
#             return None
#         fn = (getattr(u, "first_name", "") or "").strip()
#         ln = (getattr(u, "last_name", "") or "").strip()
#         if fn or ln:
#             return f"{fn} {ln}".strip()
#         return getattr(u, "username", None) or getattr(u, "email", None)
#
#     def to_internal_value(self, data):
#         """
#         Normalize empty strings to None for nullable date fields so DRF
#         doesn't raise “wrong format” for "".
#         """
#         if isinstance(data, dict):
#             for key in ("response_due_date",):
#                 if data.get(key) == "":
#                     data[key] = None
#         return super().to_internal_value(data)
#
#     def validate(self, attrs):
#         """
#         Optional: sanity check dates (e.g., due date after requested date).
#         """
#         date_req = attrs.get("date_requested") or getattr(self.instance, "date_requested", None)
#         date_due = attrs.get("response_due_date")
#         if date_req and date_due and date_due < date_req:
#             raise serializers.ValidationError({"response_due_date": "Must be on or after date_requested."})
#         return attrs
#
#
# class ReminderSerializer(serializers.ModelSerializer):
#     # Accept ISO datetimes for convenience (e.g., from JS Date.toISOString()).
#     remind_at = serializers.DateTimeField(input_formats=ISO_DATETIME_INPUTS)
#
#     class Meta:
#         model = Reminder
#         fields = ["id", "question", "remind_at", "sent"]
