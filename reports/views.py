# # reports/views.py
# from collections import defaultdict
# from datetime import date, timedelta, datetime
#
# from django.db.models import Q, Count, Min
# from django.utils import timezone
# from django.utils.dateparse import parse_date
#
# from rest_framework import permissions, viewsets
# from rest_framework.decorators import action
# from rest_framework.response import Response
# from django.utils.timezone import is_naive, make_aware, get_default_timezone
# from qa.models import Question
# from organizations.models import Company
# from django.db.models.functions import TruncDate
# from django.db.models import DateTimeField
# from django.db.models import Count
# from .serializers import (
#     SummarySerializer,
#     StatusByFolderRowSerializer,
#     TrendPayloadSerializer,
#     AgingSerializer,
#     WorkloadRowSerializer,
#     SlaByCompanyRowSerializer,
#     VolumeByCompanyRowSerializer,
# )
#
# # ---- helpers -----------------------------------------------------------------
#
# OPEN_STATUSES = ("open", "in_progress")         # “active” for backlog/aging
# ACTIVE_FOR_LISTS = ("open", "in_progress", "answered")
#
#
# def _parse_range(request):
#     """Returns naive dates [start, end] inclusive, with sensible defaults."""
#     today = timezone.localdate()
#
#     # Get the raw parameter values
#     date_from_param = request.query_params.get("date_from")
#     date_to_param = request.query_params.get("date_to")
#
#     # Only parse if the parameter is a string
#     if isinstance(date_from_param, str):
#         dfrom = parse_date(date_from_param)
#     else:
#         dfrom = date_from_param if isinstance(date_from_param, date) else None
#
#     if isinstance(date_to_param, str):
#         dto = parse_date(date_to_param)
#     else:
#         dto = date_to_param if isinstance(date_to_param, date) else None
#
#     # Apply defaults if parsing failed or no parameter provided
#     dfrom = dfrom or (today - timedelta(days=13))
#     dto = dto or today
#
#     if dfrom > dto:
#         dfrom, dto = dto, dfrom
#     return dfrom, dto
#
#
# def _base_qs(request):
#     # Only include questions from active companies
#     qs = Question.objects.filter(company__status='active')
#
#     company_id = request.query_params.get("company")
#     if company_id:
#         qs = qs.filter(company_id=company_id)
#     return qs
#
#
# def _normalize_to_date(dt_or_date):
#     """Return a date from a date/datetime, or None."""
#     if not dt_or_date:
#         return None
#     if isinstance(dt_or_date, date) and not isinstance(dt_or_date, datetime):
#         return dt_or_date
#     # datetime -> local date
#     return timezone.localtime(dt_or_date).date()
#
#
#
# def _median(nums):
#     nums = sorted(nums)
#     n = len(nums)
#     if n == 0:
#         return None
#     mid = n // 2
#     return (nums[mid] if n % 2 else (nums[mid - 1] + nums[mid]) / 2.0)
#
# def _aware(dt_or_date):
#     """
#     Return an aware datetime in the server TZ for a date/datetime.
#     """
#     if not dt_or_date:
#         return None
#     if isinstance(dt_or_date, date) and not isinstance(dt_or_date, datetime):
#         dt_or_date = datetime.combine(dt_or_date, datetime.min.time())
#     return make_aware(dt_or_date, get_default_timezone()) if is_naive(dt_or_date) else dt_or_date
#
# # ---- ViewSet -----------------------------------------------------------------
#
# class DashboardViewSet(viewsets.ViewSet):
#     permission_classes = [permissions.IsAuthenticated]
#
#
#
#     @action(detail=False, methods=["get"])
#     def summary(self, request):
#         # Don't parse date range or just ignore it
#         qs = _base_qs(request)  # Remove the .filter(created_at__date__gte=dfrom, created_at__date__lte=dto)
#
#         open_cnt = qs.filter(status="open").count()
#         answered_pending_close = qs.filter(status="answered").count()
#         overdue = qs.filter(
#             Q(response_due_date__lt=timezone.now()) &
#             ~Q(status__in=("answered", "closed"))
#         ).count()
#         unassigned = qs.filter(assigned_to__isnull=True, status__in=OPEN_STATUSES).count()
#
#         # SLA% and median TTR
#         with_due = qs.exclude(response_due_date__isnull=True)
#         hit = total = 0
#         ttrs = []
#
#         for q in with_due.only("created_at", "date_requested", "date_responded", "response_due_date"):
#             if not q.date_responded:
#                 continue
#             total += 1
#
#             # SLA hit: compare dates only
#             responded_date = _normalize_to_date(q.date_responded)
#             due_date = _normalize_to_date(q.response_due_date)
#             if responded_date and due_date and responded_date <= due_date:
#                 hit += 1
#
#             # TTR: from request time (fallback to created_at) to first/only response
#             start_dt = _aware(q.date_requested or q.created_at)
#             resp_dt = _aware(q.date_responded)
#             if start_dt and resp_dt:
#                 ttr_days = (resp_dt - start_dt).total_seconds() / 86400.0
#                 if ttr_days >= 0:  # ignore bad negatives
#                     ttrs.append(ttr_days)
#
#         sla_pct = round((hit / total) * 100, 1) if total else None
#         med_ttr = round(_median(ttrs), 2) if ttrs else None
#
#         payload = {
#             "open": open_cnt,
#             "answered_pending_close": answered_pending_close,
#             "overdue": overdue,
#             "sla_hit_pct": sla_pct,
#             "median_ttr_days": med_ttr,
#             "unassigned": unassigned,
#         }
#         return Response(SummarySerializer(payload).data)
#
#     @action(detail=False, methods=["get"])
#     def status_by_folder(self, request):
#         dfrom, dto = _parse_range(request)
#         qs = _base_qs(request).filter(created_at__date__gte=dfrom, created_at__date__lte=dto)
#
#         rows = []
#         for folder in qs.values_list("folder", flat=True).distinct():
#             if folder is None:
#                 continue
#             base = qs.filter(folder=folder)
#             rows.append({
#                 "folder": folder,
#                 "open": base.filter(status="open").count(),
#                 "in_progress": base.filter(status="in_progress").count(),
#                 "answered": base.filter(status="answered").count(),
#                 "closed": base.filter(status="closed").count(),
#             })
#         data = StatusByFolderRowSerializer(rows, many=True).data
#         return Response(data)
#
#     @action(detail=False, methods=["get"])
#     def trend(self, request):
#         """
#         { created: [{date, count}], responded: [{date, count}] }
#         interval: daily (default) or weekly (calendar weeks)
#         """
#         dfrom, dto = _parse_range(request)
#         interval = (request.query_params.get("interval") or "daily").lower()
#
#         base = _base_qs(request)
#
#         # --- created within range (works for DateTimeField created_at) ---
#         created_qs = (
#             base.filter(created_at__date__gte=dfrom, created_at__date__lte=dto)
#             .annotate(day=TruncDate("created_at"))
#             .values("day").annotate(count=Count("id")).order_by("day")
#         )
#         created_daily = [{"date": row["day"], "count": row["count"]} for row in created_qs]
#
#         # --- responded within range (DateField vs DateTimeField safe) ---
#         is_dt = isinstance(Question._meta.get_field("date_responded"), DateTimeField)
#         resp_filter = {
#             "date_responded__isnull": False,
#             **(
#                 {"date_responded__date__gte": dfrom, "date_responded__date__lte": dto}
#                 if is_dt
#                 else {"date_responded__gte": dfrom, "date_responded__lte": dto}
#             ),
#         }
#
#         responded_qs = (
#             base.filter(**resp_filter)
#             .annotate(day=TruncDate("date_responded"))  # OK for both Date & DateTime
#             .values("day").annotate(count=Count("id")).order_by("day")
#         )
#         responded_daily = [{"date": row["day"], "count": row["count"]} for row in responded_qs]
#
#         # --- collapse to ISO week if requested ---
#         if interval == "weekly":
#             from collections import defaultdict
#             from datetime import timedelta
#
#             def collapse_week(rows):
#                 agg = defaultdict(int)
#                 for r in rows:
#                     monday = r["date"] - timedelta(days=r["date"].weekday())
#                     agg[monday] += r["count"]
#                 return [{"date": d, "count": c} for d, c in sorted(agg.items())]
#
#             created = collapse_week(created_daily)
#             responded = collapse_week(responded_daily)
#         else:
#             created = created_daily
#             responded = responded_daily
#
#         return Response(TrendPayloadSerializer({"created": created, "responded": responded}).data)
#
#     @action(detail=False, methods=["get"])
#     def aging(self, request):
#         """Buckets for active items (open + in_progress), by age in days from created_at to today."""
#         _dfrom, _dto = _parse_range(request)  # range not required for aging
#         qs = _base_qs(request).filter(status__in=OPEN_STATUSES)
#
#         today = timezone.localdate()
#         buckets = {"0_3": 0, "4_7": 0, "8_14": 0, "15_30": 0, "gt_30": 0}
#         for created in qs.values_list("created_at", flat=True):
#             days = (today - timezone.localtime(created).date()).days
#             if days <= 3:
#                 buckets["0_3"] += 1
#             elif days <= 7:
#                 buckets["4_7"] += 1
#             elif days <= 14:
#                 buckets["8_14"] += 1
#             elif days <= 30:
#                 buckets["15_30"] += 1
#             else:
#                 buckets["gt_30"] += 1
#
#         return Response(AgingSerializer({"buckets": buckets}).data)
#
#     @action(detail=False, methods=["get"])
#     def assignee_workload(self, request):
#         """
#         For each assignee: open count + due soon count (due within window days, default 7).
#         Only counts statuses in OPEN_STATUSES.
#         """
#         window = int(request.query_params.get("window") or 7)
#         soon_cutoff = timezone.now() + timedelta(days=window)
#
#         qs = _base_qs(request).filter(status__in=OPEN_STATUSES)
#
#         base = (
#             qs.values("assigned_to__id", "assigned_to__username",
#                       "assigned_to__first_name", "assigned_to__last_name")
#               .annotate(open=Count("id"))
#         )
#
#         due_soon_qs = qs.filter(response_due_date__isnull=False, response_due_date__lte=soon_cutoff)
#         due_map = dict(
#             due_soon_qs
#                 .values("assigned_to_id")
#                 .annotate(c=Count("id"))
#                 .values_list("assigned_to_id", "c")
#         )
#
#         rows = []
#         for row in base:
#             uid = row["assigned_to__id"]
#             full = f"{(row['assigned_to__first_name'] or '').strip()} {(row['assigned_to__last_name'] or '').strip()}".strip()
#             display = full or row["assigned_to__username"] or "Unassigned"
#             rows.append({
#                 "assignee": display if uid else "Unassigned",
#                 "open": row["open"],
#                 "due_soon": int(due_map.get(uid, 0)),
#             })
#
#         return Response(WorkloadRowSerializer(rows, many=True).data)
#
#     # ---------- main dashboard only (no company filter expected) ----------------
#
#     @action(detail=False, methods=["get"])
#     def sla_by_company(self, request):
#         dfrom, dto = _parse_range(request)
#
#         if request.query_params.get("company"):
#             return Response(SlaByCompanyRowSerializer([], many=True).data)
#
#         # Add company__status='active' filter
#         qs = Question.objects.filter(
#             created_at__date__gte=dfrom,
#             created_at__date__lte=dto,
#             company__status='active'  # ✨ ADD THIS
#         ).exclude(response_due_date__isnull=True)
#
#         stats = defaultdict(lambda: {"hit": 0, "total": 0, "name": ""})
#
#         for q in qs.select_related("company"):
#             if not q.company_id:
#                 continue
#             stats[q.company_id]["name"] = q.company.name
#             if q.date_responded:
#                 stats[q.company_id]["total"] += 1
#
#                 responded_date = q.date_responded
#                 if hasattr(responded_date, 'date'):
#                     responded_date = responded_date.date()
#
#                 due_date = q.response_due_date
#                 if hasattr(due_date, 'date'):
#                     due_date = due_date.date()
#
#                 if responded_date <= due_date:
#                     stats[q.company_id]["hit"] += 1
#
#         rows = []
#         for cid, s in stats.items():
#             pct = round((s["hit"] / s["total"]) * 100, 1) if s["total"] else 0.0
#             rows.append({"company": s["name"], "sla": pct})
#
#         return Response(SlaByCompanyRowSerializer(rows, many=True).data)
#
#     @action(detail=False, methods=["get"])
#     def volume_by_company(self, request):
#         """Total questions created in the range, grouped by company."""
#         dfrom, dto = _parse_range(request)
#
#         if request.query_params.get("company"):
#             return Response(VolumeByCompanyRowSerializer([], many=True).data)
#
#         # Add company__status='active' filter
#         qs = (
#             Question.objects
#             .filter(
#                 created_at__date__gte=dfrom,
#                 created_at__date__lte=dto,
#                 company__status='active'  # ✨ ADD THIS
#             )
#             .values("company__name")
#             .annotate(total=Count("id"))
#             .order_by("-total")
#         )
#         rows = [{"company": r["company__name"], "total": r["total"]} for r in qs]
#         return Response(VolumeByCompanyRowSerializer(rows, many=True).data)


# reports/views.py
from collections import defaultdict
from datetime import date, timedelta, datetime

from django.db.models import Q, Count, Min
from django.utils import timezone
from django.utils.dateparse import parse_date

from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from django.utils.timezone import is_naive, make_aware, get_default_timezone
from qa.models import Question
from organizations.models import Company
from django.db.models.functions import TruncDate
from django.db.models import DateTimeField
from django.db.models import Count
from .serializers import (
    SummarySerializer,
    StatusByFolderRowSerializer,
    TrendPayloadSerializer,
    AgingSerializer,
    WorkloadRowSerializer,
    SlaByCompanyRowSerializer,
    VolumeByCompanyRowSerializer,
)

# ---- helpers -----------------------------------------------------------------

OPEN_STATUSES = ("open", "in_progress")
ACTIVE_FOR_LISTS = ("open", "in_progress", "answered")


def _parse_range(request):
    """Returns naive dates [start, end] inclusive. Returns None if no dates provided."""
    date_from_param = request.query_params.get("date_from")
    date_to_param = request.query_params.get("date_to")

    # If neither parameter is provided, return None to indicate no filtering
    if not date_from_param and not date_to_param:
        return None, None

    today = timezone.localdate()

    # Parse dates
    if isinstance(date_from_param, str):
        dfrom = parse_date(date_from_param)
    else:
        dfrom = date_from_param if isinstance(date_from_param, date) else None

    if isinstance(date_to_param, str):
        dto = parse_date(date_to_param)
    else:
        dto = date_to_param if isinstance(date_to_param, date) else None

    # Apply defaults only if one date is provided
    dfrom = dfrom or date(2000, 1, 1)  # Very old date if only date_to provided
    dto = dto or today  # Today if only date_from provided

    if dfrom > dto:
        dfrom, dto = dto, dfrom
    return dfrom, dto


def _base_qs(request):
    # Only include questions from active companies
    qs = Question.objects.filter(company__status='active')

    company_id = request.query_params.get("company")
    if company_id:
        qs = qs.filter(company_id=company_id)
    return qs


def _normalize_to_date(dt_or_date):
    """Return a date from a date/datetime, or None."""
    if not dt_or_date:
        return None
    if isinstance(dt_or_date, date) and not isinstance(dt_or_date, datetime):
        return dt_or_date
    return timezone.localtime(dt_or_date).date()


def _median(nums):
    nums = sorted(nums)
    n = len(nums)
    if n == 0:
        return None
    mid = n // 2
    return (nums[mid] if n % 2 else (nums[mid - 1] + nums[mid]) / 2.0)


def _aware(dt_or_date):
    """Return an aware datetime in the server TZ for a date/datetime."""
    if not dt_or_date:
        return None
    if isinstance(dt_or_date, date) and not isinstance(dt_or_date, datetime):
        dt_or_date = datetime.combine(dt_or_date, datetime.min.time())
    return make_aware(dt_or_date, get_default_timezone()) if is_naive(dt_or_date) else dt_or_date


# ---- ViewSet -----------------------------------------------------------------

class DashboardViewSet(viewsets.ViewSet):
    permission_classes = [permissions.IsAuthenticated]

    @action(detail=False, methods=["get"])
    def summary(self, request):
        dfrom, dto = _parse_range(request)
        qs = _base_qs(request)

        # Only apply date filter if dates are provided
        if dfrom and dto:
            qs = qs.filter(created_at__date__gte=dfrom, created_at__date__lte=dto)

        open_cnt = qs.filter(status="open").count()
        answered_pending_close = qs.filter(status="answered").count()
        overdue = qs.filter(
            Q(response_due_date__lt=timezone.now()) &
            ~Q(status__in=("answered", "closed"))
        ).count()
        unassigned = qs.filter(assigned_to__isnull=True, status__in=OPEN_STATUSES).count()

        # SLA% and median TTR
        with_due = qs.exclude(response_due_date__isnull=True)
        hit = total = 0
        ttrs = []

        for q in with_due.only("created_at", "date_requested", "date_responded", "response_due_date"):
            if not q.date_responded:
                continue
            total += 1

            responded_date = _normalize_to_date(q.date_responded)
            due_date = _normalize_to_date(q.response_due_date)
            if responded_date and due_date and responded_date <= due_date:
                hit += 1

            start_dt = _aware(q.date_requested or q.created_at)
            resp_dt = _aware(q.date_responded)
            if start_dt and resp_dt:
                ttr_days = (resp_dt - start_dt).total_seconds() / 86400.0
                if ttr_days >= 0:
                    ttrs.append(ttr_days)

        sla_pct = round((hit / total) * 100, 1) if total else None
        med_ttr = round(_median(ttrs), 2) if ttrs else None

        payload = {
            "open": open_cnt,
            "answered_pending_close": answered_pending_close,
            "overdue": overdue,
            "sla_hit_pct": sla_pct,
            "median_ttr_days": med_ttr,
            "unassigned": unassigned,
        }
        return Response(SummarySerializer(payload).data)

    @action(detail=False, methods=["get"])
    def status_by_folder(self, request):
        dfrom, dto = _parse_range(request)
        qs = _base_qs(request)

        # Only apply date filter if dates are provided
        if dfrom and dto:
            qs = qs.filter(created_at__date__gte=dfrom, created_at__date__lte=dto)

        rows = []
        for folder in qs.values_list("folder", flat=True).distinct():
            if folder is None:
                continue
            base = qs.filter(folder=folder)
            rows.append({
                "folder": folder,
                "open": base.filter(status="open").count(),
                "in_progress": base.filter(status="in_progress").count(),
                "answered": base.filter(status="answered").count(),
                "closed": base.filter(status="closed").count(),
            })
        data = StatusByFolderRowSerializer(rows, many=True).data
        return Response(data)

    @action(detail=False, methods=["get"])
    def trend(self, request):
        """
        { created: [{date, count}], responded: [{date, count}] }
        interval: daily (default) or weekly (calendar weeks)
        """
        dfrom, dto = _parse_range(request)
        interval = (request.query_params.get("interval") or "daily").lower()

        base = _base_qs(request)

        # --- created within range ---
        created_qs = base
        if dfrom and dto:
            created_qs = created_qs.filter(created_at__date__gte=dfrom, created_at__date__lte=dto)

        created_qs = (
            created_qs.annotate(day=TruncDate("created_at"))
            .values("day").annotate(count=Count("id")).order_by("day")
        )
        created_daily = [{"date": row["day"], "count": row["count"]} for row in created_qs]

        # --- responded within range ---
        is_dt = isinstance(Question._meta.get_field("date_responded"), DateTimeField)
        resp_filter = {"date_responded__isnull": False}

        if dfrom and dto:
            if is_dt:
                resp_filter.update({"date_responded__date__gte": dfrom, "date_responded__date__lte": dto})
            else:
                resp_filter.update({"date_responded__gte": dfrom, "date_responded__lte": dto})

        responded_qs = (
            base.filter(**resp_filter)
            .annotate(day=TruncDate("date_responded"))
            .values("day").annotate(count=Count("id")).order_by("day")
        )
        responded_daily = [{"date": row["day"], "count": row["count"]} for row in responded_qs]

        # --- collapse to ISO week if requested ---
        if interval == "weekly":
            def collapse_week(rows):
                agg = defaultdict(int)
                for r in rows:
                    monday = r["date"] - timedelta(days=r["date"].weekday())
                    agg[monday] += r["count"]
                return [{"date": d, "count": c} for d, c in sorted(agg.items())]

            created = collapse_week(created_daily)
            responded = collapse_week(responded_daily)
        else:
            created = created_daily
            responded = responded_daily

        return Response(TrendPayloadSerializer({"created": created, "responded": responded}).data)

    @action(detail=False, methods=["get"])
    def aging(self, request):
        """Buckets for active items (open + in_progress), by age in days from created_at to today."""
        qs = _base_qs(request).filter(status__in=OPEN_STATUSES)

        today = timezone.localdate()
        buckets = {"0_3": 0, "4_7": 0, "8_14": 0, "15_30": 0, "gt_30": 0}
        for created in qs.values_list("created_at", flat=True):
            days = (today - timezone.localtime(created).date()).days
            if days <= 3:
                buckets["0_3"] += 1
            elif days <= 7:
                buckets["4_7"] += 1
            elif days <= 14:
                buckets["8_14"] += 1
            elif days <= 30:
                buckets["15_30"] += 1
            else:
                buckets["gt_30"] += 1

        return Response(AgingSerializer({"buckets": buckets}).data)

    @action(detail=False, methods=["get"])
    def assignee_workload(self, request):
        """
        For each assignee: open count + due soon count (due within window days, default 7).
        Only counts statuses in OPEN_STATUSES.
        """
        window = int(request.query_params.get("window") or 7)
        soon_cutoff = timezone.now() + timedelta(days=window)

        qs = _base_qs(request).filter(status__in=OPEN_STATUSES)

        base = (
            qs.values("assigned_to__id", "assigned_to__username",
                      "assigned_to__first_name", "assigned_to__last_name")
            .annotate(open=Count("id"))
        )

        due_soon_qs = qs.filter(response_due_date__isnull=False, response_due_date__lte=soon_cutoff)
        due_map = dict(
            due_soon_qs
            .values("assigned_to_id")
            .annotate(c=Count("id"))
            .values_list("assigned_to_id", "c")
        )

        rows = []
        for row in base:
            uid = row["assigned_to__id"]
            full = f"{(row['assigned_to__first_name'] or '').strip()} {(row['assigned_to__last_name'] or '').strip()}".strip()
            display = full or row["assigned_to__username"] or "Unassigned"
            rows.append({
                "assignee": display if uid else "Unassigned",
                "open": row["open"],
                "due_soon": int(due_map.get(uid, 0)),
            })

        return Response(WorkloadRowSerializer(rows, many=True).data)

    # ---------- main dashboard only (no company filter expected) ----------------

    @action(detail=False, methods=["get"])
    def sla_by_company(self, request):
        dfrom, dto = _parse_range(request)

        if request.query_params.get("company"):
            return Response(SlaByCompanyRowSerializer([], many=True).data)

        qs = Question.objects.filter(company__status='active').exclude(response_due_date__isnull=True)

        # Only apply date filter if dates are provided
        if dfrom and dto:
            qs = qs.filter(created_at__date__gte=dfrom, created_at__date__lte=dto)

        stats = defaultdict(lambda: {"hit": 0, "total": 0, "name": ""})

        for q in qs.select_related("company"):
            if not q.company_id:
                continue
            stats[q.company_id]["name"] = q.company.name
            if q.date_responded:
                stats[q.company_id]["total"] += 1

                responded_date = q.date_responded
                if hasattr(responded_date, 'date'):
                    responded_date = responded_date.date()

                due_date = q.response_due_date
                if hasattr(due_date, 'date'):
                    due_date = due_date.date()

                if responded_date <= due_date:
                    stats[q.company_id]["hit"] += 1

        rows = []
        for cid, s in stats.items():
            pct = round((s["hit"] / s["total"]) * 100, 1) if s["total"] else 0.0
            rows.append({"company": s["name"], "sla": pct})

        return Response(SlaByCompanyRowSerializer(rows, many=True).data)

    @action(detail=False, methods=["get"])
    def volume_by_company(self, request):
        """Total questions created in the range, grouped by company."""
        dfrom, dto = _parse_range(request)

        if request.query_params.get("company"):
            return Response(VolumeByCompanyRowSerializer([], many=True).data)

        qs = Question.objects.filter(company__status='active')

        # Only apply date filter if dates are provided
        if dfrom and dto:
            qs = qs.filter(created_at__date__gte=dfrom, created_at__date__lte=dto)

        qs = (
            qs.values("company__name")
            .annotate(total=Count("id"))
            .order_by("-total")
        )
        rows = [{"company": r["company__name"], "total": r["total"]} for r in qs]
        return Response(VolumeByCompanyRowSerializer(rows, many=True).data)