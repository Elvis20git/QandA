# notes/views.py
from django.db.models import Q
from rest_framework import viewsets, permissions, filters
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.exceptions import PermissionDenied

from .models import Note
from .serializers import NoteSerializer

class NoteViewSet(viewsets.ModelViewSet):
    serializer_class = NoteSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = [
        "company", "visibility", "author",
        "tagged_companies",
        "folder_tags__domain",       # ✅ filter by folder code, e.g. ?folder_tags__domain=finance
    ]
    search_fields = ["title", "body"]
    ordering = ["-updated_at"]

    def get_queryset(self):
        user = self.request.user
        qs = (Note.objects
              .select_related("company", "author")
              .prefetch_related("mentioned_users", "tagged_companies", "folder_tags"))

        company_id = self.request.query_params.get("company")
        if company_id:
            qs = qs.filter(company_id=company_id)
            return qs.filter(
                Q(visibility="company") | Q(author=user) | (Q(visibility="mentions") & Q(mentioned_users=user))
            ).distinct()
        return qs.filter(Q(author=user) | Q(mentioned_users=user)).distinct()

    def perform_create(self, serializer):
        if not self.request.data.get("company"):
            raise PermissionDenied("Please include a company for this note.")
        serializer.save()
