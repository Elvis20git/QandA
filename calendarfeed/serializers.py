# calendarfeed/serializers.py
from rest_framework import serializers
from qa.models import Question, Reminder
from organizations.models import FOLDER_CHOICES

FOLDER_LABELS = dict(FOLDER_CHOICES)


def _user_display(u):
    if not u:
        return None
    fn = (u.first_name or "").strip()
    ln = (u.last_name or "").strip()
    return f"{fn} {ln}".strip() or u.username or u.email


class CalendarQuestionSerializer(serializers.Serializer):
    """
    Serializes a QA Question as an all-day calendar event on response_due_date,
    including rich 'details' used by your modal (question + response).
    """

    # top-level event fields
    id = serializers.CharField(read_only=True)
    source = serializers.CharField(read_only=True, default="question")
    title = serializers.CharField(read_only=True)
    all_day = serializers.BooleanField(read_only=True, default=True)
    date = serializers.DateField(read_only=True)

    # structured meta
    folder = serializers.SerializerMethodField()
    company = serializers.SerializerMethodField()
    status = serializers.CharField(read_only=True)
    priority = serializers.CharField(read_only=True)

    # modal payload
    details = serializers.SerializerMethodField()

    def get_folder(self, obj: Question):
        return {"code": obj.folder, "label": FOLDER_LABELS.get(obj.folder, obj.folder or "")}

    def get_company(self, obj: Question):
        return {"id": str(obj.company_id), "name": obj.company.name}

    def get_details(self, obj: Question):
        resp = getattr(obj, "response", None)
        resp_payload = None
        if resp is not None:
            attach_file_url = resp.attachment_file.url if getattr(resp, "attachment_file", None) else None
            resp_payload = {
                "responder_id": resp.responder_id,
                "responder_name": _user_display(resp.responder),
                "text": resp.text or "",
                "attachment_url": resp.attachment_url or "",
                "attachment_file_url": attach_file_url or "",
                "created_at": resp.created_at.isoformat() if getattr(resp, "created_at", None) else None,
            }
        return {
            "text": obj.text or "",
            "file_name_index": obj.file_name_index or "",
            "submitted_by": obj.submitted_by or "",
            "date_requested": obj.date_requested.isoformat() if obj.date_requested else None,
            "response_due_date": obj.response_due_date.isoformat() if obj.response_due_date else None,
            "assigned_to_id": obj.assigned_to_id,
            "assigned_to_name": _user_display(obj.assigned_to),
            "date_responded": obj.date_responded.isoformat() if obj.date_responded else None,
            "other_comments": obj.other_comments or "",
            "response": resp_payload,
        }

    def to_representation(self, obj: Question):
        label = FOLDER_LABELS.get(obj.folder, obj.folder or "")
        title_id = obj.file_name_index or str(obj.id)[:8]
        base = super().to_representation(obj)
        # enrich with computed fields
        base.update({
            "id": str(obj.id),
            "source": "question",
            "title": f"Resp. {title_id} ({label})",
            "all_day": True,
            "date": obj.response_due_date.isoformat() if obj.response_due_date else None,
            "status": obj.status,
            "priority": obj.priority,
        })
        return base


class CalendarReminderSerializer(serializers.Serializer):
    """
    Serializes a Reminder as a timed calendar item (optional layer).
    """
    id = serializers.CharField(read_only=True)
    source = serializers.CharField(read_only=True, default="reminder")
    title = serializers.CharField(read_only=True)
    all_day = serializers.BooleanField(read_only=True, default=False)
    datetime = serializers.DateTimeField(read_only=True)

    folder = serializers.SerializerMethodField()
    company = serializers.SerializerMethodField()
    status = serializers.CharField(read_only=True)
    priority = serializers.CharField(read_only=True)
    details = serializers.SerializerMethodField()

    def get_folder(self, obj: Reminder):
        q = obj.question
        return {"code": q.folder, "label": FOLDER_LABELS.get(q.folder, q.folder or "")}

    def get_company(self, obj: Reminder):
        q = obj.question
        return {"id": str(q.company_id), "name": q.company.name}

    def get_details(self, obj: Reminder):
        q = obj.question
        return {
            "question_id": str(q.id),
            "assigned_to_id": q.assigned_to_id,
            "assigned_to_name": _user_display(q.assigned_to),
        }

    def to_representation(self, obj: Reminder):
        q = obj.question
        label = FOLDER_LABELS.get(q.folder, q.folder or "")
        title_id = q.file_name_index or str(q.id)[:8]
        return {
            "id": f"rem-{obj.id}",
            "source": "reminder",
            "title": f"Reminder: {title_id} ({label})",
            "all_day": False,
            "datetime": obj.remind_at.isoformat(),
            "folder": self.get_folder(obj),
            "company": self.get_company(obj),
            "status": q.status,
            "priority": q.priority,
            "details": self.get_details(obj),
        }
