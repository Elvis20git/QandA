from celery import shared_task
from django.utils import timezone
from django.conf import settings
from django.core.mail import send_mail
from .models import Reminder

@shared_task
def send_due_reminders():
    now = timezone.now()
    qs = Reminder.objects.filter(sent=False, remind_at__lte=now).select_related('question__assigned_to','question__company')
    sent_count = 0
    for r in qs:
        q = r.question
        if q.assigned_to and q.assigned_to.email:
            send_mail(
                subject=f"[Reminder] Question due: {q.company.name}",
                message=f"Question: {q.text}\nDue: {q.response_due_date}",
                from_email=None,
                recipient_list=[q.assigned_to.email],
            )
        r.sent = True
        r.save(update_fields=['sent'])
        sent_count += 1
    return sent_count
