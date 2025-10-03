# # qa/views.py

from datetime import date
import time
import logging

from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import viewsets, permissions, filters, status
from rest_framework.decorators import action
from rest_framework.parsers import JSONParser, FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.permissions import BasePermission, SAFE_METHODS
from django_filters.rest_framework import DjangoFilterBackend

from organizations.models import Company, CompanyMember
from accounts.models import User
from .models import Question, Response as QAResponse, Reminder
from .serializers import (
    QuestionSerializer,
    ResponseSerializer,
    ReminderSerializer,
    AssignSerializer,
)
from . import services

logger = logging.getLogger("qa")


# ------------------------------ Logging mixin ------------------------------

class ViewSetLoggingMixin:
    SENSITIVE_KEYS = {"password", "token", "authorization", "email_host_password"}

    def _mask(self, data):
        try:
            if hasattr(data, "dict"):
                data = data.dict()
            if isinstance(data, (list, tuple)):
                return data
            if isinstance(data, dict):
                masked = {}
                for k, v in data.items():
                    masked[k] = "***" if str(k).lower() in self.SENSITIVE_KEYS else v
                return masked
        except Exception:
            pass
        return data

    def initial(self, request, *args, **kwargs):
        self._start_ts = time.monotonic()
        action = getattr(self, "action", request.method.lower())
        logger.info(
            "START %s.%s method=%s path=%s user=%s params=%s data=%s",
            self.__class__.__name__, action, request.method, request.get_full_path(),
            getattr(request.user, "username", None), dict(request.query_params),
            self._mask(request.data),
        )
        return super().initial(request, *args, **kwargs)

    def finalize_response(self, request, response, *args, **kwargs):
        dur_ms = (time.monotonic() - getattr(self, "_start_ts", time.monotonic())) * 1000
        action = getattr(self, "action", request.method.lower())
        try:
            rlen = len(response.data) if hasattr(response, "data") else None
        except Exception:
            rlen = None
        logger.info(
            "END   %s.%s status=%s duration_ms=%.1f resp_len=%s",
            self.__class__.__name__, action,
            getattr(response, "status_code", None), dur_ms, rlen,
        )
        return super().finalize_response(request, response, *args, **kwargs)

    def handle_exception(self, exc):
        action = getattr(self, "action", None)
        logger.exception("ERROR %s.%s %s", self.__class__.__name__, action, exc)
        return super().handle_exception(exc)


# ------------------------------ Company scoping helpers ------------------------------

class CompanyScopedMixin:
    company_param_names = ("company", "company_id")

    def _requested_company_id(self, request):
        for key in self.company_param_names:
            cid = request.query_params.get(key)
            if cid:
                return cid
        return None

    def _user_company_ids(self, user):
        ids = set()
        if getattr(user, "company_id", None):
            ids.add(str(user.company_id))
        companies_rel = getattr(user, "companies", None)
        if companies_rel is not None:
            try:
                ids.update(str(c.pk) for c in companies_rel.all())
            except Exception:
                pass
        return ids

    def _company_ids_via_membership(self, user):
        try:
            mids = CompanyMember.objects.filter(user=user).values_list("company_id", flat=True)
            return {str(c) for c in mids}
        except Exception:
            return set()

    def _all_visible_company_ids(self, user):
        return self._user_company_ids(user) | self._company_ids_via_membership(user)


# ------------------------------ Permissions ------------------------------

class IsAdminOnCreateOtherwiseAuthenticated(BasePermission):
    """
    - Only admins can CREATE questions (view.action == 'create').
    - All authenticated users can access other actions; object-level checks are done inside actions.
    """
    def has_permission(self, request, view):
        if view.action == "create":
            return request.user.is_authenticated and getattr(request.user, "role", None) == User.Role.ADMIN
        return request.user and request.user.is_authenticated


# ------------------------------ Question ViewSet ------------------------------

class QuestionViewSet(ViewSetLoggingMixin, CompanyScopedMixin, viewsets.ModelViewSet):
    serializer_class = QuestionSerializer
    permission_classes = [IsAdminOnCreateOtherwiseAuthenticated]  # keep it simple; we inspect view.action
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["company", "status", "priority", "folder", "assigned_to"]
    search_fields = ["text", "submitted_by", "file_name_index"]
    ordering = ["-created_at"]

    def get_queryset(self):
        user = self.request.user
        role = getattr(user, "role", None)
        is_super_or_staff = getattr(user, "is_superuser", False) or getattr(user, "is_staff", False)

        qs = Question.objects.all().select_related("company", "assigned_to")

        # Optional: explicit company scoping from query (?company= / ?company_id=)
        cid = self._requested_company_id(self.request)
        if cid:
            qs = qs.filter(company_id=cid)

        visible_company_ids = self._all_visible_company_ids(user)

        # Admins: see everything (within visible companies if any; else all)
        if role == User.Role.ADMIN or is_super_or_staff:
            if cid:
                return qs
            if visible_company_ids:
                return qs.filter(company_id__in=visible_company_ids)
            return qs

        # Viewers & other non-admins: see only what's assigned to them
        base = qs.filter(assigned_to=user)  # NOTE: if assigned_to is CompanyMember, use assigned_to__user=user

        if not cid and visible_company_ids:
            base = base.filter(company_id__in=visible_company_ids) | qs.filter(assigned_to=user)

        return base.distinct()

    @action(methods=["post"], detail=True)
    def assign(self, request, pk=None):
        """
        Assign a question to a company member:
        POST /api/qa/questions/{id}/assign/  { "assignee_id": "<user uuid>" }
        """
        # Optional: restrict assigning to admins only
        if getattr(request.user, "role", None) != User.Role.ADMIN and not (request.user.is_staff or request.user.is_superuser):
            return Response({"detail": "Only admins can assign questions."}, status=status.HTTP_403_FORBIDDEN)

        q = self.get_object()
        ser = AssignSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        assignee_id = ser.validated_data["assignee_id"]

        cm = get_object_or_404(
            CompanyMember.objects.select_related("user"),
            company=q.company,
            user__id=assignee_id,
        )
        updated = services.assign_question(user=request.user, question=q, assignee=cm.user)
        return Response({"ok": True, "assigned_to": str(updated.assigned_to_id)})

    @action(methods=["post"], detail=True)
    def close(self, request, pk=None):
        """
        Close a question. Only allowed when it's already 'answered'.
        """
        q = self.get_object()

        if q.status != Question.Status.ANSWERED:
            return Response(
                {"ok": False, "error": "Only answered questions can be closed."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not hasattr(q, "response"):
            return Response(
                {"ok": False, "error": "Cannot close without a response."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Optional: only admin or assignee can close
        user = request.user
        is_admin = getattr(user, "role", None) == User.Role.ADMIN or user.is_staff or user.is_superuser
        is_assignee = (q.assigned_to_id == user.id)  # if assigned_to is CompanyMember, use q.assigned_to and compare q.assigned_to.user_id
        if not (is_admin or is_assignee):
            return Response({"detail": "Not allowed to close this question."}, status=status.HTTP_403_FORBIDDEN)

        if q.status != Question.Status.CLOSED:
            q.status = Question.Status.CLOSED
            q.save(update_fields=["status", "updated_at"])

        return Response({"ok": True, "status": q.status}, status=status.HTTP_200_OK)

    @action(methods=["post"], detail=True, url_path="add_response")
    def add_response(self, request, pk=None):
        """
        Create/update the single Response for a Question.
        - Admins: can respond to any.
        - Non-admins: must be the assignee of the question.
        Accepts multipart form for file uploads.
        """
        q = self.get_object()

        # ---- object-level permission for responding ----
        user = request.user
        is_admin = getattr(user, "role", None) == User.Role.ADMIN or user.is_staff or user.is_superuser
        is_assignee = (q.assigned_to_id == user.id)  # If assigned_to is CompanyMember, switch to: q.assigned_to and compare q.assigned_to.user_id
        if not (is_admin or is_assignee):
            return Response({"detail": "You are not allowed to respond to this question."}, status=status.HTTP_403_FORBIDDEN)

        logger.info(
            "add_response: question_id=%s company=%s payload=%s",
            q.id,
            getattr(q.company, "name", getattr(q.company, "id", None)),
            self._mask(request.data),
        )

        ser = ResponseSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)

        resp_obj = services.create_response(
            user=request.user,
            question=q,
            text=ser.validated_data.get("text", ""),
            attachment_file=ser.validated_data.get("attachment_file"),
            attachment_url=ser.validated_data.get("attachment_url", ""),
        )

        # Safety: auto-mark answered with a response date if appropriate
        if q.status in [Question.Status.OPEN, Question.Status.IN_PROGRESS] and not q.date_responded:
            q.status = Question.Status.ANSWERED
            q.date_responded = timezone.localdate()
            q.save(update_fields=["status", "date_responded"])

        logger.info("add_response: saved response_id=%s question_status=%s", resp_obj.id, q.status)
        return Response(
            ResponseSerializer(resp_obj, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


# ------------------------------ Response ViewSet ------------------------------

class ResponseViewSet(ViewSetLoggingMixin, CompanyScopedMixin, viewsets.ModelViewSet):
    serializer_class = ResponseSerializer
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser, FormParser, MultiPartParser]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["question"]
    search_fields = ["text"]
    ordering = ["-created_at"]

    def get_queryset(self):
        user = self.request.user
        role = getattr(user, "role", None)
        is_super_or_staff = getattr(user, "is_superuser", False) or getattr(user, "is_staff", False)

        qs = QAResponse.objects.all().select_related("question", "responder", "question__company")

        cid = self._requested_company_id(self.request)
        if cid:
            qs = qs.filter(question__company_id=cid)

        visible_company_ids = self._all_visible_company_ids(user)

        if role == User.Role.ADMIN or is_super_or_staff:
            if cid:
                return qs
            if visible_company_ids:
                return qs.filter(question__company_id__in=visible_company_ids)
            return qs

        # Viewers/others: only responses for questions assigned to them
        base = qs.filter(question__assigned_to=user)  # if CompanyMember, use question__assigned_to__user=user
        if not cid and visible_company_ids:
            base = base.filter(question__company_id__in=visible_company_ids) | qs.filter(question__assigned_to=user)
        return base.distinct()


# ------------------------------ Reminder ViewSet ------------------------------

class ReminderViewSet(ViewSetLoggingMixin, CompanyScopedMixin, viewsets.ModelViewSet):
    serializer_class = ReminderSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ["question"]
    ordering = ["-remind_at"]

    def get_queryset(self):
        user = self.request.user
        role = getattr(user, "role", None)
        is_super_or_staff = getattr(user, "is_superuser", False) or getattr(user, "is_staff", False)

        qs = Reminder.objects.all().select_related("question", "question__company")

        cid = self._requested_company_id(self.request)
        if cid:
            qs = qs.filter(question__company_id=cid)

        visible_company_ids = self._all_visible_company_ids(user)

        if role == User.Role.ADMIN or is_super_or_staff:
            if cid:
                return qs
            if visible_company_ids:
                return qs.filter(question__company_id__in=visible_company_ids)
            return qs

        # Viewers/others: only reminders on questions assigned to them
        base = qs.filter(question__assigned_to=user)  # if CompanyMember, use question__assigned_to__user=user
        if not cid and visible_company_ids:
            base = base.filter(question__company_id__in=visible_company_ids) | qs.filter(question__assigned_to=user)
        return base.distinct()


























#
# from datetime import date
# import time
# import logging
#
# from django.shortcuts import get_object_or_404
# from django.utils import timezone
# from rest_framework import viewsets, permissions, filters, status
# from rest_framework.decorators import action
# from rest_framework.parsers import JSONParser, FormParser, MultiPartParser
# from rest_framework.response import Response
# from django_filters.rest_framework import DjangoFilterBackend
# from organizations.models import Company, CompanyMember
# from .models import Question, Response as QAResponse, Reminder
# from .serializers import (
#     QuestionSerializer,
#     ResponseSerializer,
#     ReminderSerializer,
#     AssignSerializer,
# )
# from . import services
# from accounts.models import User
# from rest_framework.permissions import BasePermission, SAFE_METHODS
#
#
# logger = logging.getLogger("qa")
#
#
# class ViewSetLoggingMixin:
#     SENSITIVE_KEYS = {"password", "token", "authorization", "email_host_password"}
#
#     def _mask(self, data):
#         try:
#             if hasattr(data, "dict"):
#                 data = data.dict()
#             if isinstance(data, (list, tuple)):
#                 return data
#             if isinstance(data, dict):
#                 masked = {}
#                 for k, v in data.items():
#                     masked[k] = "***" if str(k).lower() in self.SENSITIVE_KEYS else v
#                 return masked
#         except Exception:
#             pass
#         return data
#
#     def initial(self, request, *args, **kwargs):
#         self._start_ts = time.monotonic()
#         action = getattr(self, "action", request.method.lower())
#         logger.info(
#             "START %s.%s method=%s path=%s user=%s params=%s data=%s",
#             self.__class__.__name__, action, request.method, request.get_full_path(),
#             getattr(request.user, "username", None), dict(request.query_params),
#             self._mask(request.data),
#         )
#         return super().initial(request, *args, **kwargs)
#
#     def finalize_response(self, request, response, *args, **kwargs):
#         dur_ms = (time.monotonic() - getattr(self, "_start_ts", time.monotonic())) * 1000
#         action = getattr(self, "action", request.method.lower())
#         try:
#             rlen = len(response.data) if hasattr(response, "data") else None
#         except Exception:
#             rlen = None
#         logger.info(
#             "END   %s.%s status=%s duration_ms=%.1f resp_len=%s",
#             self.__class__.__name__, action,
#             getattr(response, "status_code", None), dur_ms, rlen,
#         )
#         return super().finalize_response(request, response, *args, **kwargs)
#
#     def handle_exception(self, exc):
#         action = getattr(self, "action", None)
#         logger.exception("ERROR %s.%s %s", self.__class__.__name__, action, exc)
#         return super().handle_exception(exc)
#
#
# class CompanyScopedMixin:
#     company_param_names = ("company", "company_id")
#
#     def _requested_company_id(self, request):
#         for key in self.company_param_names:
#             cid = request.query_params.get(key)
#             if cid:
#                 return cid
#         return None
#
#     def _user_company_ids(self, user):
#         ids = set()
#         if getattr(user, "company_id", None):
#             ids.add(str(user.company_id))
#         companies_rel = getattr(user, "companies", None)
#         if companies_rel is not None:
#             try:
#                 ids.update(str(c.pk) for c in companies_rel.all())
#             except Exception:
#                 pass
#         return ids
#
#
# class CanCreateQuestion(BasePermission):
#     """
#     Only users with role=admin can create questions.
#     Read operations are allowed for authenticated users (further filtered in get_queryset).
#     """
#     def has_permission(self, request, view):
#         if request.method in SAFE_METHODS:
#             return request.user and request.user.is_authenticated
#         # Non-safe methods (POST, PUT, PATCH, DELETE) — for your ask we only strictly gate POST
#         if request.method == "POST":
#             return getattr(request.user, "role", None) == User.Role.ADMIN
#         # For updates/deletes you can keep your existing behavior, or also restrict to admins:
#         return request.user and request.user.is_authenticated
#
# class QuestionViewSet(ViewSetLoggingMixin, CompanyScopedMixin, viewsets.ModelViewSet):
#     serializer_class = QuestionSerializer
#     permission_classes = [permissions.IsAuthenticated, CanCreateQuestion]
#     parser_classes = [JSONParser, FormParser, MultiPartParser]
#
#     filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
#     filterset_fields = ["company", "status", "priority", "folder", "assigned_to"]
#     search_fields = ["text", "submitted_by", "file_name_index"]
#     ordering = ["-created_at"]
#
#     def get_queryset(self):
#         qs = Question.objects.all().select_related("company", "assigned_to")
#
#         # Optional: company scoping from query (?company=...)
#         cid = self._requested_company_id(self.request)
#         if cid:
#             qs = qs.filter(company_id=cid)
#
#         user = self.request.user
#
#         # Keep your existing company-allowlist logic for non super staff
#         if not (getattr(user, "is_superuser", False) and getattr(user, "is_staff", False)):
#             allowed = self._user_company_ids(user)
#             if allowed:
#                 qs = qs.filter(company_id__in=allowed)
#             else:
#                 qs = qs.none()
#
#         # Role-based visibility
#         role = getattr(user, "role", None)
#
#         # Admins can see everything (within allowed companies)
#         if role == User.Role.ADMIN or getattr(user, "is_superuser", False):
#             return qs
#
#         # Viewers see only questions assigned to them
#         if role == User.Role.VIEWER:
#             return qs.filter(assigned_to=user)
#
#         # Default (e.g., MEMBER/INVITEE): also only questions assigned to them.
#         # If you prefer members to also see ones they created, you can OR in another condition.
#         return qs.filter(assigned_to=user)
#
#     @action(methods=["post"], detail=True)
#     def assign(self, request, pk=None):
#         """
#         Assign a question to a company member:
#         POST /api/qa/questions/{id}/assign/  { "assignee_id": "<user uuid>" }
#         """
#         q = self.get_object()
#         ser = AssignSerializer(data=request.data)
#         ser.is_valid(raise_exception=True)
#         assignee_id = ser.validated_data["assignee_id"]
#
#         # Ensure assignee belongs to the same company
#         cm = get_object_or_404(
#             CompanyMember.objects.select_related("user"),
#             company=q.company,
#             user__id=assignee_id,
#         )
#         updated = services.assign_question(user=request.user, question=q, assignee=cm.user)
#         return Response({"ok": True, "assigned_to": str(updated.assigned_to_id)})
#
#     @action(methods=["post"], detail=True)
#     def close(self, request, pk=None):
#         """
#         Close a question. We only allow closing when it's already 'answered'
#         (i.e., has a response). Returns {"ok": true, "status": "closed"}.
#         """
#         q = self.get_object()  # company-scoped by get_queryset()
#
#         # optional rule: must be answered before closing
#         if q.status != Question.Status.ANSWERED:
#             return Response(
#                 {"ok": False, "error": "Only answered questions can be closed."},
#                 status=status.HTTP_400_BAD_REQUEST,
#             )
#
#         # (optional) ensure a response exists
#         if not hasattr(q, "response"):
#             return Response(
#                 {"ok": False, "error": "Cannot close without a response."},
#                 status=status.HTTP_400_BAD_REQUEST,
#             )
#
#         if q.status != Question.Status.CLOSED:
#             q.status = Question.Status.CLOSED
#             q.save(update_fields=["status", "updated_at"])
#
#         # TODO (optional): record QAActivity, send notification, etc.
#         return Response({"ok": True, "status": q.status}, status=status.HTTP_200_OK)
#
#
#     @action(methods=["post"], detail=True, url_path="add_response")
#     def add_response(self, request, pk=None):
#         """
#         Create/update the single Response for a Question and auto-ensure subfolders.
#         Accepts multipart form for file uploads.
#         """
#         q = self.get_object()
#         logger.info(
#             "add_response: question_id=%s company=%s payload=%s",
#             q.id,
#             getattr(q.company, "name", getattr(q.company, "id", None)),
#             self._mask(request.data),
#         )
#
#         # Validate attachments & text using serializer
#         ser = ResponseSerializer(data=request.data, context={"request": request})
#         ser.is_valid(raise_exception=True)
#
#         resp_obj = services.create_response(
#             user=request.user,
#             question=q,
#             text=ser.validated_data.get("text", ""),
#             attachment_file=ser.validated_data.get("attachment_file"),
#             attachment_url=ser.validated_data.get("attachment_url", ""),
#         )
#
#         # Date/status handled in service, but keep this as a safety update
#         if q.status in [Question.Status.OPEN, Question.Status.IN_PROGRESS] and not q.date_responded:
#             q.status = Question.Status.ANSWERED
#             q.date_responded = timezone.localdate()
#             q.save(update_fields=["status", "date_responded"])
#
#         logger.info("add_response: saved response_id=%s question_status=%s", resp_obj.id, q.status)
#         return Response(ResponseSerializer(resp_obj).data, status=status.HTTP_201_CREATED)
#
#
# class ResponseViewSet(ViewSetLoggingMixin, CompanyScopedMixin, viewsets.ModelViewSet):
#     serializer_class = ResponseSerializer
#     permission_classes = [permissions.IsAuthenticated]
#     parser_classes = [JSONParser, FormParser, MultiPartParser]
#     filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
#     filterset_fields = ["question"]
#     search_fields = ["text"]
#     ordering = ["-created_at"]
#
#     def get_queryset(self):
#         qs = QAResponse.objects.all().select_related("question", "responder", "question__company")
#         cid = self._requested_company_id(self.request)
#         if cid:
#             qs = qs.filter(question__company_id=cid)
#
#         user = self.request.user
#         if not (getattr(user, "is_superuser", False) and getattr(user, "is_staff", False)):
#             allowed = self._user_company_ids(user)
#             if allowed:
#                 qs = qs.filter(question__company_id__in=allowed)
#
#         return qs
#
#
# class ReminderViewSet(ViewSetLoggingMixin, CompanyScopedMixin, viewsets.ModelViewSet):
#     serializer_class = ReminderSerializer
#     permission_classes = [permissions.IsAuthenticated]
#     filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
#     filterset_fields = ["question"]
#     ordering = ["-remind_at"]
#
#     def get_queryset(self):
#         qs = Reminder.objects.all().select_related("question", "question__company")
#         cid = self._requested_company_id(self.request)
#         if cid:
#             qs = qs.filter(question__company_id=cid)
#
#         user = self.request.user
#         if not (getattr(user, "is_superuser", False) and getattr(user, "is_staff", False)):
#             allowed = self._user_company_ids(user)
#             if allowed:
#                 qs = qs.filter(question__company_id__in=allowed)
#
#         return qs
























# from datetime import date
# import time
# import logging
#
# from django.utils import timezone
# from rest_framework import viewsets, permissions, filters
# from rest_framework.decorators import action
# from rest_framework.response import Response
# from django_filters.rest_framework import DjangoFilterBackend  # pip install django-filter
#
# from .models import Question, Response as QAResponse, Reminder
# from .serializers import QuestionSerializer, ResponseSerializer, ReminderSerializer
#
# logger = logging.getLogger("qa")  # make sure it's configured in settings.py
#
#
# class ViewSetLoggingMixin:
#     """Logs every request hitting this ViewSet (start, end, errors)."""
#
#     SENSITIVE_KEYS = {"password", "token", "authorization", "email_host_password"}
#
#     def _mask(self, data):
#         try:
#             if hasattr(data, "dict"):
#                 data = data.dict()
#             if isinstance(data, (list, tuple)):
#                 return data
#             if isinstance(data, dict):
#                 masked = {}
#                 for k, v in data.items():
#                     masked[k] = "***" if str(k).lower() in self.SENSITIVE_KEYS else v
#                 return masked
#         except Exception:
#             pass
#         return data
#
#     def initial(self, request, *args, **kwargs):
#         self._start_ts = time.monotonic()
#         action = getattr(self, "action", request.method.lower())
#         logger.info(
#             "START %s.%s method=%s path=%s user=%s params=%s data=%s",
#             self.__class__.__name__, action, request.method, request.get_full_path(),
#             getattr(request.user, "username", None), dict(request.query_params),
#             self._mask(request.data),
#         )
#         return super().initial(request, *args, **kwargs)
#
#     def finalize_response(self, request, response, *args, **kwargs):
#         dur_ms = (time.monotonic() - getattr(self, "_start_ts", time.monotonic())) * 1000
#         action = getattr(self, "action", request.method.lower())
#         try:
#             rlen = len(response.data) if hasattr(response, "data") else None
#         except Exception:
#             rlen = None
#         logger.info(
#             "END   %s.%s status=%s duration_ms=%.1f resp_len=%s",
#             self.__class__.__name__, action,
#             getattr(response, "status_code", None), dur_ms, rlen,
#         )
#         return super().finalize_response(request, response, *args, **kwargs)
#
#     def handle_exception(self, exc):
#         action = getattr(self, "action", None)
#         logger.exception("ERROR %s.%s %s", self.__class__.__name__, action, exc)
#         return super().handle_exception(exc)
#
#
# class CompanyScopedMixin:
#     """
#     Helpers to restrict querysets to a single company (?company / ?company_id)
#     and also to the set of companies the user is allowed to see.
#     """
#
#     company_param_names = ("company", "company_id")
#
#     def _requested_company_id(self, request):
#         for key in self.company_param_names:
#             cid = request.query_params.get(key)
#             if cid:
#                 return cid
#         return None
#
#     def _user_company_ids(self, user):
#         # Adjust to your membership model. We try common patterns:
#         ids = set()
#
#         # Single FK like user.company_id
#         if getattr(user, "company_id", None):
#             ids.add(str(user.company_id))
#
#         # M2M like user.companies
#         companies_rel = getattr(user, "companies", None)
#         if companies_rel is not None:
#             try:
#                 ids.update(str(c.pk) for c in companies_rel.all())
#             except Exception:
#                 pass
#
#         # If neither exists, return empty set; superusers bypass below.
#         return ids
#
#
# class QuestionViewSet(ViewSetLoggingMixin, CompanyScopedMixin, viewsets.ModelViewSet):
#     serializer_class = QuestionSerializer
#     permission_classes = [permissions.IsAuthenticated]
#
#     # search/sort + explicit filterable fields, incl. company
#     filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
#     filterset_fields = ["company", "status", "priority", "folder", "assigned_to"]
#     search_fields = ["text", "submitted_by", "file_name_index"]
#     ordering = ["-created_at"]
#
#     def get_queryset(self):
#         qs = Question.objects.all().select_related("company", "assigned_to")
#
#         # 1) Filter by explicit company parameter if provided
#         cid = self._requested_company_id(self.request)
#         if cid:
#             qs = qs.filter(company_id=cid)
#
#         # 2) Fence by user's allowed companies (unless superuser/staff)
#         user = self.request.user
#         if not (getattr(user, "is_superuser", False) and getattr(user, "is_staff", False)):
#             allowed = self._user_company_ids(user)
#             if allowed:
#                 qs = qs.filter(company_id__in=allowed)
#
#         return qs
#
#     @action(methods=["post"], detail=True)
#     def add_response(self, request, pk=None):
#         question = self.get_object()  # already company-scoped by get_queryset()
#         logger.info(
#             "add_response: question_id=%s company=%s payload=%s",
#             question.id,
#             getattr(question.company, "name", getattr(question.company, "id", None)),
#             self._mask(request.data),
#         )
#         ser = ResponseSerializer(data=request.data)
#         try:
#             ser.is_valid(raise_exception=True)
#             resp_obj = ser.save(question=question, responder=request.user)
#             question.status = Question.Status.ANSWERED
#             question.date_responded = timezone.localdate()
#             question.save(update_fields=["status", "date_responded"])
#             logger.info(
#                 "add_response: saved response_id=%s question_status=%s",
#                 resp_obj.id, question.status,
#             )
#             return Response(ResponseSerializer(resp_obj).data)
#         except Exception:
#             logger.exception("add_response failed for question_id=%s", question.id)
#             raise
#
#
# class ResponseViewSet(ViewSetLoggingMixin, CompanyScopedMixin, viewsets.ModelViewSet):
#     serializer_class = ResponseSerializer
#     permission_classes = [permissions.IsAuthenticated]
#     filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
#     filterset_fields = ["question"]  # you can add more if needed
#     search_fields = ["text"]
#     ordering = ["-created_at"]
#
#     def get_queryset(self):
#         qs = QAResponse.objects.all().select_related("question", "responder", "question__company")
#
#         cid = self._requested_company_id(self.request)
#         if cid:
#             qs = qs.filter(question__company_id=cid)
#
#         user = self.request.user
#         if not (getattr(user, "is_superuser", False) and getattr(user, "is_staff", False)):
#             allowed = self._user_company_ids(user)
#             if allowed:
#                 qs = qs.filter(question__company_id__in=allowed)
#
#         return qs
#
#
# class ReminderViewSet(ViewSetLoggingMixin, CompanyScopedMixin, viewsets.ModelViewSet):
#     serializer_class = ReminderSerializer
#     permission_classes = [permissions.IsAuthenticated]
#     filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
#     filterset_fields = ["question"]
#     ordering = ["-remind_at"]
#
#     def get_queryset(self):
#         qs = Reminder.objects.all().select_related("question", "question__company")
#
#         cid = self._requested_company_id(self.request)
#         if cid:
#             qs = qs.filter(question__company_id=cid)
#
#         user = self.request.user
#         if not (getattr(user, "is_superuser", False) and getattr(user, "is_staff", False)):
#             allowed = self._user_company_ids(user)
#             if allowed:
#                 qs = qs.filter(question__company_id__in=allowed)
#
#         return qs
