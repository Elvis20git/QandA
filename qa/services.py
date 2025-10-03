# qa/services.py
from django.db import transaction
from folders.models import Subfolder

QUESTIONS = "Questions"
RESPONSES = "Responses"

def ensure_qr_subfolders(company, domain):
    """
    Returns (questions_sf, responses_sf) for (company, domain).
    Creates them if missing (top-level, parent=None).
    """
    qs_sf, _ = Subfolder.objects.get_or_create(
        company=company, domain=domain, name=QUESTIONS, parent=None,
        defaults={"description": "Auto-created for questions"},
    )
    rs_sf, _ = Subfolder.objects.get_or_create(
        company=company, domain=domain, name=RESPONSES, parent=None,
        defaults={"description": "Auto-created for responses"},
    )
    return qs_sf, rs_sf

@transaction.atomic
def create_question(*, user, company, folder, **payload):
    from .models import Question, QAActivity
    qs_sf, _rs_sf = ensure_qr_subfolders(company, folder)
    q = Question.objects.create(company=company, folder=folder, subfolder=qs_sf, **payload)
    QAActivity.objects.create(company=company, actor=user, action="question.created", question=q, meta={"folder": folder})
    return q

@transaction.atomic
def assign_question(*, user, question, assignee):
    from .models import QAActivity, Question
    prev = question.assigned_to_id
    question.assigned_to = assignee
    if question.status == Question.Status.OPEN:
        question.status = Question.Status.IN_PROGRESS
    question.save(update_fields=["assigned_to", "status", "updated_at"])
    QAActivity.objects.create(
        company=question.company,
        actor=user,
        action="question.assigned",
        question=question,
        meta={"from": prev, "to": assignee_id_or_none(assignee)},
    )
    return question

def assignee_id_or_none(u): return getattr(u, "id", None)

@transaction.atomic
def create_response(*, user, question, text="", attachment_file=None, attachment_url=""):
    from .models import Response, QAActivity, Question as Q
    _qs_sf, rs_sf = ensure_qr_subfolders(question.company, question.folder)

    resp, created = Response.objects.get_or_create(
        question=question,
        defaults={
            "responder": user,
            "text": text,
            "attachment_file": attachment_file,
            "attachment_url": attachment_url,
            "file_name_index": question.file_name_index,
            "subfolder": rs_sf,
        },
    )
    if not created:
        # Update existing one-to-one response (if you want to allow overwrite)
        resp.responder = user
        resp.text = text or resp.text
        if attachment_file:
            resp.attachment_file = attachment_file
        if attachment_url:
            resp.attachment_url = attachment_url
        resp.subfolder = rs_sf
        resp.file_name_index = question.file_name_index
        resp.save()

    # Advance status to ANSWERED (customize as needed)
    if question.status in [Q.Status.OPEN, Q.Status.IN_PROGRESS]:
        question.status = Q.Status.ANSWERED
        question.save(update_fields=["status", "updated_at"])

    QAActivity.objects.create(
        company=question.company,
        actor=user,
        action="response.created" if created else "response.updated",
        question=question,
        response=resp,
        meta={"file_name_index": question.file_name_index},
    )
    return resp
