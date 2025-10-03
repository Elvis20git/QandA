# calendarfeed/views.py
from datetime import timedelta
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Q

from qa.models import Question

def _parse_date(s, default):
    if not s:
        return default
    d = parse_date(s)
    return d or default

class EventsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        start = request.query_params.get("start")
        end = request.query_params.get("end")
        company_id = request.query_params.get("company")
        mine = request.query_params.get("mine", "1")  # default: only my items
        include_reminders = request.query_params.get("include_reminders", "0")

        if not (start and end):
            return Response({"detail": "start and end (YYYY-MM-DD) are required."},
                            status=status.HTTP_400_BAD_REQUEST)

        qs = Question.objects.all().select_related("company", "assigned_to")
        if company_id:
            qs = qs.filter(company_id=company_id)
        if mine == "1":
            qs = qs.filter(assigned_to_id=request.user.id)
        qs = qs.filter(
            Q(response_due_date__gte=start) &
            Q(response_due_date__lte=end) &
            ~Q(status="closed")
        )

        events = []
        for q in qs:
            events.append({
                "id": str(q.id),                 # question id
                "source": "question",
                "title": q.text[:120],
                "date": q.response_due_date.isoformat() if q.response_due_date else None,
                "all_day": True,
                "folder": {"code": q.folder, "label": dict(getattr(q, "folder").__class__.choices, **{}) if False else q.get_folder_display()},
                "company": {"id": str(q.company_id), "name": q.company.name},
                "status": q.status,
                "priority": q.priority,
                "details": {
                    "text": q.text,
                    "assigned_to_name": getattr(q.assigned_to, "get_full_name", lambda:"")() or getattr(q.assigned_to, "username", None),
                    "file_name_index": q.file_name_index,
                    "submitted_by": q.submitted_by,
                    "date_requested": q.date_requested.isoformat() if q.date_requested else None,
                    "date_responded": q.date_responded.isoformat() if q.date_responded else None,
                    "response": (
                        {
                            "responder_name": (q.response.responder.get_full_name() or q.response.responder.username) if q.response and q.response.responder else None,
                            "text": q.response.text if q.response else None,
                            "attachment_url": q.response.attachment_url if q.response else None,
                            "attachment_file_url": (q.response.attachment_file.url if q.response and q.response.attachment_file else None),
                        } if hasattr(q, "response") and q.response else None
                    ),
                },
            })

        return Response({"events": events})
