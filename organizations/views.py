# # organizations/views.py
#
# from rest_framework import viewsets, permissions
# from .models import Company, CompanyMember, CompanyStatusHistory
# from .serializers import CompanySerializer, CompanyMemberSerializer, CompanyStatusHistorySerializer
# from rest_framework.response import Response
# from rest_framework.decorators import action
#
# class CompanyViewSet(viewsets.ModelViewSet):
#     queryset = Company.objects.all().order_by('-created_at')
#     serializer_class = CompanySerializer
#     permission_classes = [permissions.IsAuthenticated]
#
#     @action(detail=True, methods=['get'], url_path='dashboard')
#     def dashboard(self, request, pk=None):
#         company = self.get_object()
#         date_from = request.query_params.get("date_from")
#         date_to = request.query_params.get("date_to")
#         stats = company.compute_dashboard(date_from=date_from, date_to=date_to)
#
#         return Response({
#             "header": stats.header,
#             "folder_analysis": stats.folder_analysis,
#             "priority_analysis": stats.priority_analysis,
#         })
#
#     @action(detail=True, methods=['post'], url_path='deactivate')
#     def deactivate(self, request, pk=None):
#         company = self.get_object()
#         reason = request.data.get('reason', '')
#
#         if not reason:
#             return Response(
#                 {"error": "Reason is required for deactivation"},
#                 status=400
#             )
#
#         old_status = company.status
#         company.status = 'inactive'
#         company.save()
#
#         # Log the status change
#         CompanyStatusHistory.objects.create(
#             company=company,
#             old_status=old_status,
#             new_status='inactive',
#             reason=reason,
#             changed_by=request.user
#         )
#
#         serializer = self.get_serializer(company)
#         return Response(serializer.data)
#
#     @action(detail=True, methods=['post'], url_path='activate')
#     def activate(self, request, pk=None):
#         company = self.get_object()
#         reason = request.data.get('reason', '')
#
#         old_status = company.status
#         company.status = 'active'
#         company.save()
#
#         # Log the status change (reason is optional for activation)
#         if reason:
#             CompanyStatusHistory.objects.create(
#                 company=company,
#                 old_status=old_status,
#                 new_status='active',
#                 reason=reason,
#                 changed_by=request.user
#             )
#
#         serializer = self.get_serializer(company)
#         return Response(serializer.data)
#
# class CompanyMemberViewSet(viewsets.ModelViewSet):
#     queryset = CompanyMember.objects.all()
#     serializer_class = CompanyMemberSerializer
#     permission_classes = [permissions.IsAuthenticated]
#
#
# class CompanyStatusHistoryViewSet(viewsets.ReadOnlyModelViewSet):
#     queryset = CompanyStatusHistory.objects.all().select_related('company', 'changed_by').order_by('-created_at')
#     serializer_class = CompanyStatusHistorySerializer
#     permission_classes = [permissions.IsAuthenticated]
#
#     def get_queryset(self):
#         queryset = super().get_queryset()
#         company_id = self.request.query_params.get('company')
#         if company_id:
#             queryset = queryset.filter(company_id=company_id)
#         return queryset



# organizations/views.py
from rest_framework import viewsets, permissions, status
from rest_framework.response import Response
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, SAFE_METHODS

from .models import Company, CompanyMember, CompanyStatusHistory
from .serializers import (
    CompanySerializer,
    CompanyMemberSerializer,
    CompanyStatusHistorySerializer,
)
from accounts.models import User


# ---------- Permissions ----------

class IsAdminOrReadOnly(BasePermission):
    """
    Read (SAFE_METHODS) requires authentication.
    Write operations require role=admin (or staff/superuser).
    Also guards custom actions: activate/deactivate.
    """
    def _is_admin(self, user):
        return (
            getattr(user, "role", None) == User.Role.ADMIN
            or getattr(user, "is_staff", False)
            or getattr(user, "is_superuser", False)
        )

    def has_permission(self, request, view):
        # Allow read-only for authenticated users
        if request.method in SAFE_METHODS:
            return request.user and request.user.is_authenticated

        # Custom actions that modify state must be admin
        if getattr(view, "action", None) in {"activate", "deactivate"}:
            return request.user.is_authenticated and self._is_admin(request.user)

        # All other writes (create/update/partial_update/destroy) must be admin
        return request.user.is_authenticated and self._is_admin(request.user)

    def has_object_permission(self, request, view, obj):
        # Same logic at object level
        if request.method in SAFE_METHODS:
            return request.user and request.user.is_authenticated

        if getattr(view, "action", None) in {"activate", "deactivate"}:
            return self._is_admin(request.user)

        return self._is_admin(request.user)


# ---------- ViewSets ----------

class CompanyViewSet(viewsets.ModelViewSet):
    queryset = Company.objects.all().order_by('-created_at')
    serializer_class = CompanySerializer
    permission_classes = [IsAdminOrReadOnly]

    @action(detail=True, methods=['get'], url_path='dashboard', permission_classes=[permissions.IsAuthenticated])
    def dashboard(self, request, pk=None):
        """
        Read-only analytics endpoint — accessible to any authenticated user.
        """
        company = self.get_object()
        date_from = request.query_params.get("date_from")
        date_to = request.query_params.get("date_to")
        stats = company.compute_dashboard(date_from=date_from, date_to=date_to)

        return Response({
            "header": stats.header,
            "folder_analysis": stats.folder_analysis,
            "priority_analysis": stats.priority_analysis,
        })

    @action(detail=True, methods=['post'], url_path='deactivate')
    def deactivate(self, request, pk=None):
        """
        Only admins can deactivate a company.
        """
        # Extra safety (permission class already enforces)
        user = request.user
        if not (
            getattr(user, "role", None) == User.Role.ADMIN
            or user.is_staff or user.is_superuser
        ):
            return Response({"detail": "Only admins can deactivate companies."},
                            status=status.HTTP_403_FORBIDDEN)

        company = self.get_object()
        reason = request.data.get('reason', '')

        if not reason:
            return Response({"error": "Reason is required for deactivation"},
                            status=status.HTTP_400_BAD_REQUEST)

        old_status = company.status
        company.status = 'inactive'
        company.save(update_fields=["status"])

        CompanyStatusHistory.objects.create(
            company=company,
            old_status=old_status,
            new_status='inactive',
            reason=reason,
            changed_by=request.user
        )

        serializer = self.get_serializer(company, context={"request": request})
        return Response(serializer.data)

    @action(detail=True, methods=['post'], url_path='activate')
    def activate(self, request, pk=None):
        """
        Only admins can activate a company.
        """
        # Extra safety (permission class already enforces)
        user = request.user
        if not (
            getattr(user, "role", None) == User.Role.ADMIN
            or user.is_staff or user.is_superuser
        ):
            return Response({"detail": "Only admins can activate companies."},
                            status=status.HTTP_403_FORBIDDEN)

        company = self.get_object()
        reason = request.data.get('reason', '')

        old_status = company.status
        company.status = 'active'
        company.save(update_fields=["status"])

        # Reason optional for activation
        if reason:
            CompanyStatusHistory.objects.create(
                company=company,
                old_status=old_status,
                new_status='active',
                reason=reason,
                changed_by=request.user
            )

        serializer = self.get_serializer(company, context={"request": request})
        return Response(serializer.data)


class CompanyMemberViewSet(viewsets.ModelViewSet):
    """
    If you also want membership changes to be admin-only,
    keep IsAdminOrReadOnly here. Otherwise swap back to IsAuthenticated.
    """
    queryset = CompanyMember.objects.all()
    serializer_class = CompanyMemberSerializer
    permission_classes = [IsAdminOrReadOnly]


class CompanyStatusHistoryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = CompanyStatusHistory.objects.select_related('company', 'changed_by').order_by('-created_at')
    serializer_class = CompanyStatusHistorySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = super().get_queryset()
        company_id = self.request.query_params.get('company')
        if company_id:
            queryset = queryset.filter(company_id=company_id)
        return queryset
