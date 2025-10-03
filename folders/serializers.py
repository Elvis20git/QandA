from rest_framework import serializers
from .models import Subfolder
from qa.models import Question, Response

class SubfolderSerializer(serializers.ModelSerializer):
    # timestamps mapped to your *_at fields
    created  = serializers.DateTimeField(source="created_at", read_only=True)
    modified = serializers.DateTimeField(source="updated_at", read_only=True)

    # counts – safe even when queryset isn't annotated
    questions_count = serializers.SerializerMethodField()
    responses_count = serializers.SerializerMethodField()

    class Meta:
        model = Subfolder
        fields = [
            "id", "company", "domain", "name", "parent", "description",
            "questions_count", "responses_count",
            "created", "modified",
        ]
        read_only_fields = ["created", "modified"]

    def get_questions_count(self, obj):
        # when annotated in the queryset
        if hasattr(obj, "questions_count"):
            return obj.questions_count
        # fallback (e.g., on create/retrieve without annotate)
        try:
            return obj.questions.count()
        except Exception:
            return 0

    def get_responses_count(self, obj):
        if hasattr(obj, "responses_count"):
            return obj.responses_count
        try:
            from qa.models import Response as QAResponse  # local import avoids circulars
            return QAResponse.objects.filter(question__subfolder=obj).count()
        except Exception:
            return 0

class SubfolderItemQuestionSerializer(serializers.ModelSerializer):
    ref = serializers.SerializerMethodField()
    folder = serializers.CharField(source="get_folder_display")
    created = serializers.DateTimeField(source="created_at", read_only=True)
    modified = serializers.DateTimeField(source="updated_at", read_only=True)

    class Meta:
        model = Question
        fields = ["id", "ref", "text", "folder", "response_due_date", "status", "created", "modified"]

    def get_ref(self, obj):
        return f"RQ-{str(obj.id)[:8].upper()}"

class SubfolderItemResponseSerializer(serializers.ModelSerializer):
    ref = serializers.SerializerMethodField()
    to_ref = serializers.SerializerMethodField()
    created = serializers.DateTimeField(source="created_at", read_only=True)
    modified = serializers.DateTimeField(source="updated_at", read_only=True)

    class Meta:
        model = Response
        fields = ["id", "ref", "to_ref", "text", "attachment_url", "created", "modified"]

    def get_ref(self, obj):
        return f"RS-{str(obj.id)[:8].upper()}"

    def get_to_ref(self, obj):
        return f"RQ-{str(obj.question.id)[:8].upper()}"
