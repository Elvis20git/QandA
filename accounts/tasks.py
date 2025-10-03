from celery import shared_task
from django.core.mail import send_mail

@shared_task
def send_basic_email(subject, message, recipients):
    send_mail(subject=subject, message=message, from_email=None, recipient_list=recipients)
