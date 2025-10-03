from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone
from datetime import timedelta
from .models import Question, Reminder
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.contrib.auth import get_user_model
from django.db import transaction
from .models import Question, Response, QAActivity
from notifications.utils import notify_user
from notifications.tasks import (
    send_question_assigned_email,
    send_response_posted_email,
)

User = get_user_model()

@receiver(post_save, sender=Question)
def create_default_reminders(sender, instance: Question, created, **kwargs):
    if created and instance.response_due_date:
        # Two reminders: 48h before and 24h before due date
        dt = timezone.make_aware(timezone.datetime.combine(instance.response_due_date, timezone.datetime.min.time()))
        for hours in (48, 24):
            remind_at = dt - timedelta(hours=hours)
            if remind_at > timezone.now():
                Reminder.objects.create(question=instance, remind_at=remind_at)

def _latest_assigner_for(question: Question):
    # Try to find who assigned it last; if none, return None
    act = (
        QAActivity.objects.filter(question=question, action="question.assigned")
        .order_by("-created_at")
        .first()
    )
    return act.actor if act and act.actor else None

def _company_admins(company):
    return User.objects.filter(is_company_admin=True, companymember__company=company).distinct()

def _question_url(question: Question):
    # Adjust to your frontend route
    from django.conf import settings
    base = getattr(settings, "FRONTEND_URL", None)
    return f"{base}/companies/{question.company_id}/qa/{question.id}" if base else None

@receiver(post_save, sender=Question)
def on_question_saved(sender, instance: Question, created, **kwargs):
    """
    - If created with assignee OR existing question's assignee changed: email + WS notify assignee.
    """
    # We need to detect assignee change; fetch previous value if not created
    assignee_changed = False
    if not created and instance.pk:
        try:
            old = Question.objects.get(pk=instance.pk)
            assignee_changed = old.assigned_to_id != instance.assigned_to_id
        except Question.DoesNotExist:
            pass
    if created:
        assignee_changed = bool(instance.assigned_to_id)

    if assignee_changed and instance.assigned_to and instance.assigned_to.email:
        ctx = {
            "company_name": instance.company.name,
            "folder": instance.folder,
            "file_name_index": instance.file_name_index,
            "priority": instance.priority,
            "response_due_date": instance.response_due_date,
            "question_text": instance.text,
            "question_url": _question_url(instance),
        }

        title = "New question assigned"
        body = f"{instance.company.name} • {instance.file_name_index or 'Question'}"

        # WS + DB notification immediately
        notify_user(instance.assigned_to, title, body)

        # Email via Celery after commit
        def _email():
            send_question_assigned_email.delay(instance.assigned_to.email, ctx)
        transaction.on_commit(_email)

        # Optional: activity log
        QAActivity.objects.create(
            company=instance.company,
            actor=getattr(instance, "_actor", None),  # if view attaches ._actor
            action="question.assigned",
            question=instance,
            meta={"assignee_id": instance.assigned_to_id},
        )

@receiver(post_save, sender=Response)
def on_response_created(sender, instance: Response, created, **kwargs):
    if not created:
        return
    q = instance.question

    # Who should be notified? Prefer the assigner. Fallback: all company admins.
    assigner = _latest_assigner_for(q)
    recipients = []
    if assigner and assigner.email:
        recipients = [assigner]
    else:
        recipients = list(_company_admins(q.company).exclude(email="").all())

    if not recipients:
        return

    ctx = {
        "company_name": q.company.name,
        "folder": q.folder,
        "file_name_index": q.file_name_index,
        "response_text": instance.text,
        "question_url": _question_url(q),
    }

    title = "Response posted"
    body = f"{q.company.name} • {q.file_name_index or 'Question'}"

    # WS + DB for each recipient
    for user in recipients:
        notify_user(user, title, body)

    # Emails after commit
    def _email():
        for user in recipients:
            send_response_posted_email.delay(user.email, ctx)
    transaction.on_commit(_email)