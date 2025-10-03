# notifications/utils.py
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.utils import timezone
from .models import Notification

def notify_user(user, title: str, body: str):
    Notification.objects.create(user=user, title=title, body=body)
    channel_layer = get_channel_layer()
    if channel_layer:
        async_to_sync(channel_layer.group_send)(
            f"user_{user.id}",
            {
                "type": "push_notification",
                "payload": {
                    "event": "notification",
                    "title": title,
                    "body": body,
                    "timestamp": timezone.now().isoformat(),
                },
            },
        )
