from django.db.models.signals import post_save
from django.dispatch import receiver
from qa.models import Response
from .tasks import create_notification

@receiver(post_save, sender=Response)
def notify_on_response(sender, instance: Response, created, **kwargs):
    if created and instance.question.assigned_to:
        assigner_id = instance.question.assigned_to.id  # simplified: notify assignee as placeholder
        create_notification.delay(assigner_id, "New response submitted", f"Question: {instance.question.text[:80]}")
