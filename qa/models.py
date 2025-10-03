# qa/models.py
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.conf import settings
from core.models import TimeStampedModel, UUIDModel
from organizations.models import Company, FOLDER_CHOICES
from folders.models import Subfolder
import os

ALLOWED_RESPONSE_EXTS = {".pdf", ".xlsx", ".xls", ".doc", ".docx", ".csv", ".png", ".jpg", ".jpeg"}

def response_upload_path(instance, filename):
    # e.g. responses/<company>/<folder>/<file_name_index>/<original_filename>
    q = instance.question
    folder_slug = q.folder
    safe_company = str(q.company.id)
    return f"responses/{safe_company}/{folder_slug}/{q.file_name_index}/{filename}"

class Question(UUIDModel, TimeStampedModel):
    class Status(models.TextChoices):
        OPEN = 'open', 'Open'
        IN_PROGRESS = 'in_progress', 'In Progress'
        ANSWERED = 'answered', 'Answered'
        CLOSED = 'closed', 'Closed'

    class Priority(models.TextChoices):
        HIGH = 'high', 'High'
        MEDIUM = 'medium', 'Medium'
        LOW = 'low', 'Low'

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='questions')
    folder = models.CharField(max_length=40, choices=FOLDER_CHOICES)
    text = models.TextField()
    file_name_index = models.CharField(max_length=255, blank=True)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.MEDIUM)
    submitted_by = models.CharField(max_length=255)
    date_requested = models.DateField()
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_questions')
    response_due_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    date_responded = models.DateField(null=True, blank=True)
    other_comments = models.TextField(blank=True)

    # must live in the auto "Questions" subfolder
    subfolder = models.ForeignKey(
        Subfolder,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="questions",
        help_text="Auto-assigned to the 'Questions' subfolder for this (company, folder)."
    )

    class Meta:
        indexes = [
            models.Index(fields=["company", "folder", "file_name_index"]),
        ]
        constraints = [
            models.UniqueConstraint(fields=["company", "file_name_index"], name="uq_company_file_index"),
        ]

    def clean(self):
        if self.subfolder and self.subfolder.name.lower() != "questions":
            raise ValidationError("Question.subfolder must be the 'Questions' subfolder.")

    def __str__(self):
        return f"{self.company.name} | {self.text[:40]}..."

class Response(TimeStampedModel):
    question = models.OneToOneField(Question, on_delete=models.CASCADE, related_name='response')
    responder = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    text = models.TextField(blank=True)

    # keep both file options; file field preferred
    attachment_url = models.URLField(blank=True)
    attachment_file = models.FileField(upload_to=response_upload_path, blank=True, null=True)

    # denormalized for fast lookup/search (copied from Question)
    file_name_index = models.CharField(max_length=255, blank=True)

    # must live in the auto "Responses" subfolder
    subfolder = models.ForeignKey(
        Subfolder,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="responses",
        help_text="Auto-assigned to the 'Responses' subfolder for the Question's (company, folder)."
    )

    def clean(self):
        if self.subfolder and self.subfolder.name.lower() != "responses":
            raise ValidationError("Response.subfolder must be the 'Responses' subfolder.")
        if self.attachment_file:
            ext = os.path.splitext(self.attachment_file.name)[1].lower()
            if ext not in ALLOWED_RESPONSE_EXTS:
                raise ValidationError(f"Unsupported file type: {ext}")

class QAActivity(TimeStampedModel):
    """
    Audit trail for accountability.
    Examples:
      action: 'question.created', 'question.assigned', 'response.created', 'status.changed'
      meta: small JSON with deltas (from->to), file names, etc.
    """
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="qa_activities")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=64)
    question = models.ForeignKey(Question, on_delete=models.SET_NULL, null=True, blank=True, related_name="activities")
    response = models.ForeignKey(Response, on_delete=models.SET_NULL, null=True, blank=True, related_name="activities")
    meta = models.JSONField(default=dict, blank=True)

class Reminder(TimeStampedModel):
    question = models.ForeignKey(
        "qa.Question",  # use string to avoid circular refs
        on_delete=models.CASCADE,
        related_name="reminders",
    )
    remind_at = models.DateTimeField()
    sent = models.BooleanField(default=False)

    class Meta:
        ordering = ("-remind_at",)

    def __str__(self):
        return f"Reminder for Q:{self.question_id} at {self.remind_at}"