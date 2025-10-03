# notifications/tasks.py
from celery import shared_task
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.conf import settings

def _send_html_email(subject: str, to_email: str, template: str, context: dict):
    html = render_to_string(template, context)
    text = render_to_string("emails/plain_fallback.txt", context)  # super short
    msg = EmailMultiAlternatives(
        subject=subject,
        body=text,
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
        to=[to_email],
    )
    msg.attach_alternative(html, "text/html")
    msg.send(fail_silently=False)

@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def send_question_assigned_email(self, assignee_email: str, context: dict):
    try:
        _send_html_email(
            subject=f"[Q&A] New question assigned: {context.get('file_name_index') or 'Question'}",
            to_email=assignee_email,
            template="emails/question_assigned.html",
            context=context,
        )
    except Exception as exc:
        raise self.retry(exc=exc)

@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def send_response_posted_email(self, notify_email: str, context: dict):
    try:
        _send_html_email(
            subject=f"[Q&A] Response posted for: {context.get('file_name_index') or 'Question'}",
            to_email=notify_email,
            template="emails/response_posted.html",
            context=context,
        )
    except Exception as exc:
        raise self.retry(exc=exc)
