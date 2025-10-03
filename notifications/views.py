# notifications/views.py


from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema, extend_schema_view
from .models import Notification
from .serializers import NotificationSerializer


@extend_schema_view(
    list=extend_schema(description="List all notifications for the authenticated user"),
    retrieve=extend_schema(description="Retrieve a specific notification"),
)
class NotificationViewSet(viewsets.ModelViewSet):
    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Notification.objects.filter(user=self.request.user).order_by('-created_at')

    @extend_schema(
        description="Mark a specific notification as read",
        request=None,
        responses={200: NotificationSerializer}
    )
    @action(detail=True, methods=['patch'], url_path='mark-read')
    def mark_read(self, request, pk=None):
        """Mark a notification as read"""
        notification = self.get_object()
        notification.is_read = True
        notification.save()
        serializer = self.get_serializer(notification)
        return Response(serializer.data)

    @extend_schema(
        description="Mark all notifications as read for the authenticated user",
        request=None,
        responses={200: {'type': 'object', 'properties': {'marked_read': {'type': 'integer'}}}}
    )
    @action(detail=False, methods=['post'], url_path='mark-all-read')
    def mark_all_read(self, request):
        """Mark all user notifications as read"""
        updated = self.get_queryset().filter(is_read=False).update(is_read=True)
        return Response({'marked_read': updated}, status=status.HTTP_200_OK)
