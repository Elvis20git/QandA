# folders/views.py
from django.db.models import Count, Q
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
# from core.permissions import HasCompanyPermission
from organizations.models import Company
from qa.models import Question, Response as QAResponse
from .models import Subfolder
from .serializers import (
    SubfolderSerializer,
    SubfolderItemQuestionSerializer,
    SubfolderItemResponseSerializer,
)
from django.db.models.functions import Coalesce

import logging

log = logging.getLogger("qa")

def company_ids_for_user(user):
    # If you have a CompanyMember model (you do), use memberships:
    return list(user.companymember_set.values_list("company_id", flat=True))


class SubfolderViewSet(viewsets.ModelViewSet):
    """
    /api/folders/subfolders/
    /api/folders/subfolders/{id}/
    /api/folders/subfolders/{id}/items/?include=questions,responses,documents
    /api/folders/subfolders/link-question/  (POST {question_id, subfolder_id})
    """
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = SubfolderSerializer

    def get_queryset(self):
        qs = Subfolder.objects.all()

        # annotate counts:
        # questions_count: questions linked directly to this subfolder
        # responses_count: number of questions in this subfolder that have a response
        qs = qs.annotate(
            questions_count=Coalesce(Count("questions", distinct=True), 0),
            responses_count=Coalesce(Count("questions__response", distinct=True), 0),
        )

        company_id = self.request.query_params.get("company")
        if company_id:
            qs = qs.filter(company_id=company_id)
        domain = self.request.query_params.get("domain")
        if domain:
            qs = qs.filter(domain=domain)
        return qs.order_by("domain", "name")

    @action(detail=True, methods=["get"], url_path="items")
    def items(self, request, pk=None):
        """
        Returns items in this subfolder. Use ?include=questions,responses,documents
        """
        subfolder = self.get_object()
        include = (request.query_params.get("include") or "").lower().split(",")
        include = [x.strip() for x in include if x.strip()]

        payload = {}

        if not include or "questions" in include:
            qs = (
                Question.objects
                .filter(subfolder=subfolder)
                .select_related("assigned_to", "company")
                .order_by("-created_at")
            )
            payload["questions"] = [
                {
                    "id": str(q.id),
                    "text": q.text,
                    "file_name_index": q.file_name_index,
                    "status": q.status,
                    "response_due_date": q.response_due_date,
                    "date_responded": q.date_responded,
                    "assigned_to": str(q.assigned_to_id) if q.assigned_to_id else None,
                    "assigned_to_name": (
                        (q.assigned_to.get_full_name() or q.assigned_to.username)
                        if q.assigned_to_id else None
                    ),
                }
                for q in qs
            ]

        if not include or "responses" in include:
            rs = (
                QAResponse.objects
                .filter(question__subfolder=subfolder)
                .select_related("question", "responder")
                .order_by("-created_at")
            )
            payload["responses"] = [
                {
                    "id": r.id,
                    "question_id": str(r.question_id),
                    "responder": (r.responder.get_full_name() or r.responder.username) if r.responder_id else None,
                    "created": r.created_at,
                    "text": r.text[:200] if r.text else "",
                }
                for r in rs
            ]

        # If you don’t yet have a Document model, return an empty list.
        if not include or "documents" in include:
            payload["documents"] = []

        return Response(payload, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"], url_path="link-question")
    def link_question(self, request):
        """
        Link a Question to a Subfolder.
        Body: { "question_id": "<uuid>", "subfolder_id": "<uuid>" }
        """
        question_id = request.data.get("question_id")
        subfolder_id = request.data.get("subfolder_id")
        if not question_id or not subfolder_id:
            return Response({"detail": "question_id and subfolder_id are required."},
                            status=status.HTTP_400_BAD_REQUEST)

        try:
            subfolder = Subfolder.objects.get(pk=subfolder_id)
        except Subfolder.DoesNotExist:
            return Response({"detail": "Subfolder not found."}, status=status.HTTP_404_NOT_FOUND)

        try:
            q = Question.objects.get(pk=question_id)
        except Question.DoesNotExist:
            return Response({"detail": "Question not found."}, status=status.HTTP_404_NOT_FOUND)

        # Optional: Validate company/domain alignment
        if q.company_id != subfolder.company_id or q.folder != subfolder.domain:
            return Response({"detail": "Question and Subfolder must belong to the same company & domain."},
                            status=status.HTTP_400_BAD_REQUEST)

        q.subfolder = subfolder
        q.save(update_fields=["subfolder", "updated_at"])
        return Response({"ok": True}, status=status.HTTP_200_OK)

# class SubfolderViewSet(viewsets.ModelViewSet):
#     serializer_class = SubfolderSerializer
#     permission_classes = [permissions.IsAuthenticated]
#
#     def get_queryset(self):
#         qs = Subfolder.objects.all()
#         user = self.request.user
#
#         # membership ids (safe even if related name differs; fallback to empty)
#         try:
#             allowed_company_ids = list(
#                 user.companymember_set.values_list("company_id", flat=True)
#             )
#         except Exception:
#             allowed_company_ids = []
#
#         # Only enforce the membership filter if the user actually has memberships
#         # (or keep it strict unless user is superuser — your call)
#         if allowed_company_ids and not user.is_superuser:
#             qs = qs.filter(company_id__in=allowed_company_ids)
#
#         company_id = self.request.query_params.get("company")
#         domain = self.request.query_params.get("domain")
#
#         if company_id:
#             qs = qs.filter(company_id=company_id)
#         if domain:
#             qs = qs.filter(domain=domain)
#
#         log.info(
#             "Subfolders list user=%s company=%s domain=%s count=%s",
#             user, company_id, domain, qs.count()
#         )
#
#         return qs.annotate(
#             questions_count=Count("questions", distinct=True),
#             responses_count=Count("questions__response", distinct=True),
#         )