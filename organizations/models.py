#organizations/models.py

from django.db import models
from django.conf import settings
from core.models import TimeStampedModel, UUIDModel
from django.db.models import Count, Q, F, FloatField, Case, When
from django.utils import timezone
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

FOLDER_CHOICES = [
    ('general', 'General Company Information'),
    ('finance', 'Finance'),
    ('indebtedness', 'Indebtedness'),
    ('operations', 'Operations'),
    ('contracts', 'Contracts'),
    ('employees', 'Employees'),
    ('impact_she', 'Impact, Sustainability and SHE'),
    ('intellectual property', 'Intellectual Property'),
    ('litigation', 'Litigation'),
    ('insurance', 'Insurance'),
    ('CIS', 'Computer & Information Systems'),
]

@dataclass
class DashboardStats:
    header: Dict[str, Any]
    folder_analysis: List[Dict[str, Any]]
    priority_analysis: List[Dict[str, Any]]

class Company(UUIDModel, TimeStampedModel):
    name = models.CharField(max_length=255, unique=True)
    status = models.CharField(
        max_length=20,
        choices=[('active','Active'),('inactive','Inactive'),('suspended','Suspended')],
        default='active'
    )
    notes = models.TextField(blank=True)
    access_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.name

    # ---------- DASHBOARD AGGREGATION ----------
    def compute_dashboard(
        self,
        date_from: Optional[str] = None,   # 'YYYY-MM-DD'
        date_to: Optional[str] = None,     # 'YYYY-MM-DD'
    ) -> DashboardStats:
        """
        Compute per-company dashboard stats in one go.
        date range filters apply to Question.date_requested if provided.
        """
        from qa.models import Question  # local import to avoid circulars

        today = timezone.now().date()

        qs = Question.objects.filter(company=self)

        # Optional date filter (by when the question was requested)
        if date_from and date_to:
            qs = qs.filter(date_requested__range=[date_from, date_to])
        elif date_from:
            qs = qs.filter(date_requested__gte=date_from)
        elif date_to:
            qs = qs.filter(date_requested__lte=date_to)

        OPEN = Question.Status.OPEN
        IN_PROGRESS = Question.Status.IN_PROGRESS
        ANSWERED = Question.Status.ANSWERED
        CLOSED = Question.Status.CLOSED

        # Header cards
        total = qs.count()
        open_new = qs.filter(status=OPEN).count()
        pending = qs.filter(status=IN_PROGRESS).count()
        answered = qs.filter(status=ANSWERED).count()
        overdue = qs.filter(
            ~Q(status__in=[CLOSED, ANSWERED]),
            response_due_date__lt=today
        ).count()

        completion_rate = round((answered / total) * 100, 2) if total else 0.0

        header = {
            "total_questions": total,
            "open_new": open_new,
            "pending": pending,
            "answered": answered,
            "overdue": overdue,
            "completion_rate": completion_rate,  # %
        }

        # Folder analysis
        folder_qs = (
            qs.values("folder")
            .annotate(
                total=Count("id"),
                open_new=Count("id", filter=Q(status=OPEN)),
                pending=Count("id", filter=Q(status=IN_PROGRESS)),
                answered=Count("id", filter=Q(status=ANSWERED)),
                overdue=Count("id", filter=Q(~Q(status__in=[CLOSED, ANSWERED]) & Q(response_due_date__lt=today))),
            )
            .annotate(
                completion_rate=Case(
                    When(total__gt=0, then=(F("answered") * 100.0) / F("total")),
                    default=0.0,
                    output_field=FloatField(),
                )
            )
            .order_by()
        )
        folder_analysis = list(folder_qs)

        # Priority analysis
        priority_qs = (
            qs.values("priority")
            .annotate(
                total=Count("id"),
                open_new=Count("id", filter=Q(status=OPEN)),
                pending=Count("id", filter=Q(status=IN_PROGRESS)),
                answered=Count("id", filter=Q(status=ANSWERED)),
                overdue=Count("id", filter=Q(~Q(status__in=[CLOSED, ANSWERED]) & Q(response_due_date__lt=today))),
            )
            .annotate(
                completion_rate=Case(
                    When(total__gt=0, then=(F("answered") * 100.0) / F("total")),
                    default=0.0,
                    output_field=FloatField(),
                )
            )
            .order_by()
        )
        priority_analysis = list(priority_qs)

        return DashboardStats(
            header=header,
            folder_analysis=folder_analysis,
            priority_analysis=priority_analysis,
        )

class CompanyContact(TimeStampedModel):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='contacts')
    name = models.CharField(max_length=200)
    email = models.EmailField()
    phone = models.CharField(max_length=50, blank=True)

class CompanyMember(TimeStampedModel):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='members')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    role = models.CharField(max_length=50, default='member')

    class Meta:
        unique_together = ('company','user')


class CompanyStatusHistory(TimeStampedModel):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='status_history')
    old_status = models.CharField(max_length=20)
    new_status = models.CharField(max_length=20)
    reason = models.TextField()
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)