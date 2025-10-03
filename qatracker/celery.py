import os
from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "qatracker.settings")
app = Celery("qatracker")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()

# Use a safe worker pool on Windows
if os.name == "nt":
    app.conf.worker_pool = "solo"  # or "threads"
    app.conf.worker_concurrency = 1  # adjust if you switch to threads
