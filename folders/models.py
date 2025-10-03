# folders/models.py
from django.db import models
from django.conf import settings
from core.models import TimeStampedModel, UUIDModel
from organizations.models import Company, FOLDER_CHOICES

class Subfolder(UUIDModel, TimeStampedModel):
    """
    Per-company hierarchical subfolders under a main domain (from FOLDER_CHOICES).
    Example: domain='finance', name='Budget 2025', parent=<Subfolder or None>
    """
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="subfolders")
    domain = models.CharField(max_length=40, choices=FOLDER_CHOICES)  # main folder domain
    name = models.CharField(max_length=255)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="children")
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        unique_together = ("company", "domain", "name", "parent")
        ordering = ("domain", "name")

    def __str__(self):
        path = self.path
        return f"{self.company.name} | {path}"

    @property
    def path(self):
        parts = [self.name]
        p = self.parent
        while p:
            parts.append(p.name)
            p = p.parent
        return " / ".join(reversed(parts))
