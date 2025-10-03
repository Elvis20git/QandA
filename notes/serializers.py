# notes/serializers.py
from rest_framework import serializers
from django.contrib.auth import get_user_model
from organizations.models import Company, FOLDER_CHOICES
from .models import Note, NoteFolderTag

User = get_user_model()

FOLDER_CHOICES_MAP = dict(FOLDER_CHOICES)
FOLDER_CODES = [c for c, _ in FOLDER_CHOICES]

class MentionedUserSerializer(serializers.ModelSerializer):
    handle = serializers.SerializerMethodField()
    class Meta:
        model = User
        fields = ["id", "first_name", "last_name", "email", "handle"]
    def get_handle(self, obj):
        return (obj.username or obj.email or "").split("@")[0]

class CompanyLiteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = ["id", "name", "status"]

class NoteSerializer(serializers.ModelSerializer):
    created  = serializers.DateTimeField(source="created_at", read_only=True)
    modified = serializers.DateTimeField(source="updated_at", read_only=True)

    company_name = serializers.CharField(source="company.name", read_only=True)
    author_name  = serializers.SerializerMethodField(read_only=True)

    mentioned_users = MentionedUserSerializer(many=True, read_only=True)
    mentioned_user_ids = serializers.PrimaryKeyRelatedField(
        source="mentioned_users", queryset=User.objects.all(), many=True, write_only=True, required=False
    )

    # ✅ New: folder tags — write codes, read labels
    folder_domains = serializers.ListField(
        child=serializers.ChoiceField(choices=FOLDER_CODES),
        write_only=True, required=False
    )
    folders = serializers.SerializerMethodField(read_only=True)

    tagged_companies = CompanyLiteSerializer(many=True, read_only=True)
    tagged_company_ids = serializers.PrimaryKeyRelatedField(
        source="tagged_companies", queryset=Company.objects.all(), many=True, write_only=True, required=False
    )

    class Meta:
        model = Note
        fields = [
            "id", "company", "company_name",
            "author", "author_name",
            "title", "body", "visibility", "due_at",
            "mentioned_users", "mentioned_user_ids",
            # removed: subfolder_ids
            "folder_domains", "folders",          # ✅ here
            "tagged_companies", "tagged_company_ids",
            "created", "modified",
        ]
        read_only_fields = ["author", "created", "modified"]

    def get_author_name(self, obj):
        return obj.author.get_full_name() or obj.author.username or obj.author.email

    def get_folders(self, obj):
        # return [{code, label}, ...]
        codes = list(obj.folder_tags.values_list("domain", flat=True))
        return [{"code": c, "label": FOLDER_CHOICES_MAP.get(c, c)} for c in codes]

    def create(self, validated_data):
        mentioned = validated_data.pop("mentioned_users", [])
        tagged_comps = validated_data.pop("tagged_companies", [])
        folder_domains = validated_data.pop("folder_domains", [])
        validated_data["author"] = self.context["request"].user

        note = super().create(validated_data)
        if mentioned:     note.mentioned_users.set(mentioned)
        if tagged_comps:  note.tagged_companies.set(tagged_comps)
        if folder_domains:
            NoteFolderTag.objects.bulk_create([
                NoteFolderTag(note=note, domain=code) for code in set(folder_domains)
            ])
        return note

    def update(self, instance, validated_data):
        mentioned = validated_data.pop("mentioned_users", None)
        tagged_comps = validated_data.pop("tagged_companies", None)
        folder_domains = validated_data.pop("folder_domains", None)

        instance = super().update(instance, validated_data)

        if mentioned is not None:
            instance.mentioned_users.set(mentioned)
        if tagged_comps is not None:
            instance.tagged_companies.set(tagged_comps)
        if folder_domains is not None:
            instance.folder_tags.all().delete()
            NoteFolderTag.objects.bulk_create([
                NoteFolderTag(note=instance, domain=code) for code in set(folder_domains)
            ])
        return instance
