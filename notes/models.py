# notes/models.py
from django.db import models
from django.conf import settings
from core.models import TimeStampedModel, UUIDModel
from organizations.models import Company, FOLDER_CHOICES

class Note(UUIDModel, TimeStampedModel):
    VISIBILITY = (
        ("mentions", "Mentions only"),
        ("company", "Company (all members)"),
        ("private", "Private (author only)"),
    )

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="company_notes")
    tagged_companies = models.ManyToManyField(Company, blank=True, related_name="tagged_notes")

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notes_authored")
    title = models.CharField(max_length=255)
    body = models.TextField(blank=True)
    visibility = models.CharField(max_length=16, choices=VISIBILITY, default="mentions")
    due_at = models.DateTimeField(null=True, blank=True)

    mentioned_users = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="notes_mentioned")

    # ✅ New: tags for top-level folders/domains (not subfolders)
    #     Stored in a separate table so we can filter efficiently.
    #     (ArrayField would work too but ties you to Postgres.)
    #     Use related_name 'folder_tags' to query/filter via folder_tags__domain.
    # -------------------------------------------------------------------------
    # remove: subfolders = models.ManyToManyField(Subfolder, blank=True, related_name="notes")
    # -------------------------------------------------------------------------

    class Meta:
        ordering = ("-updated_at",)

class NoteFolderTag(models.Model):
    note = models.ForeignKey(Note, on_delete=models.CASCADE, related_name="folder_tags")
    domain = models.CharField(max_length=40, choices=FOLDER_CHOICES)

    class Meta:
        unique_together = ("note", "domain")
        indexes = [
            models.Index(fields=["domain"]),
            models.Index(fields=["note", "domain"]),
        ]

    def __str__(self):
        return f"{self.note_id} • {self.domain}"
