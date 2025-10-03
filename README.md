# Q&A Internal Tracking Tool (Django + DRF)

Generated scaffold on 2025-09-05.
Includes apps: core, accounts, organizations, qa, notifications, reports.

## Quickstart
```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
export DJANGO_SETTINGS_MODULE=qatracker.settings
python manage.py makemigrations
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

### Celery (with Redis)
```bash
celery -A qatracker worker -l info
celery -A qatracker beat -l info
```

### Env vars (example)
```
SECRET_KEY=your-secret
DEBUG=1
ALLOWED_HOSTS=*
DB_NAME=qatracker
DB_USER=postgres
DB_PASSWORD=postgres
DB_HOST=127.0.0.1
DB_PORT=5432
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=1
EMAIL_HOST_USER=you@example.com
EMAIL_HOST_PASSWORD=app-password
DEFAULT_FROM_EMAIL=you@example.com
CELERY_BROKER_URL=redis://127.0.0.1:6379/0
CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/1
```
