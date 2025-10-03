#accounts/models.py

from django.contrib.auth.models import AbstractUser
from django.db import models

class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = 'admin', 'Admin/Coordinator'
        MEMBER = 'member', 'Team Member'
        VIEWER = 'viewer', 'View Only'
        INVITEE = 'invitee', 'Invitee (limited)'

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)
    is_company_admin = models.BooleanField(default=False)

    def __str__(self):
        return self.get_full_name() or self.username
